package com.neuroaudit.ingestion;

import com.neuroaudit.common.ApiExceptions.BadRequestException;
import com.neuroaudit.common.AppProperties;
import com.neuroaudit.common.SecretSanitizer;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.UUID;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

/** Stores and validates uploaded ZIP source archives under per-user/project directories. */
@Service
public class ArchiveStorageService {

    private final Path storageRoot;

    public ArchiveStorageService(AppProperties properties) {
        this.storageRoot = Paths.get(properties.storage().dir()).toAbsolutePath().normalize();
    }

    public StoredArchive storeZipArchive(UUID ownerId, UUID projectId, MultipartFile file) {
        if (file == null || file.isEmpty()) {
            throw new BadRequestException("Uploaded ZIP archive cannot be empty");
        }
        String sanitizedName = sanitizeFilename(file.getOriginalFilename());
        byte[] bytes;
        try {
            bytes = file.getBytes();
        } catch (IOException ex) {
            throw new BadRequestException("Unable to read uploaded ZIP archive");
        }
        if (!hasZipSignature(bytes)) {
            throw new BadRequestException("Uploaded file is not a valid ZIP archive");
        }

        Path projectDir = storageRoot
                .resolve(ownerId.toString())
                .resolve(projectId.toString())
                .normalize();
        if (!projectDir.startsWith(storageRoot)) {
            throw new BadRequestException("Invalid archive destination path");
        }

        try {
            Files.createDirectories(projectDir);
            Path destination = projectDir.resolve("source.zip").normalize();
            Files.write(destination, bytes);
            return new StoredArchive(sanitizedName, destination.toString(), bytes.length);
        } catch (IOException ex) {
            throw new IllegalStateException("Failed to persist uploaded repository archive", ex);
        }
    }

    public byte[] loadArchiveBytes(String archivePath) {
        if (archivePath == null || archivePath.isBlank()) {
            throw new BadRequestException("Project does not have a stored ZIP archive");
        }
        Path resolved = Paths.get(archivePath).toAbsolutePath().normalize();
        if (!resolved.startsWith(storageRoot) || !Files.isRegularFile(resolved)) {
            throw new BadRequestException("Stored project ZIP archive could not be found");
        }
        try {
            return Files.readAllBytes(resolved);
        } catch (IOException ex) {
            throw new IllegalStateException("Unable to read stored project ZIP archive", ex);
        }
    }

    public void deleteArchiveIfPresent(String archivePath) {
        if (archivePath == null || archivePath.isBlank()) {
            return;
        }
        Path resolved = Paths.get(archivePath).toAbsolutePath().normalize();
        if (!resolved.startsWith(storageRoot)) {
            return;
        }
        try {
            Files.deleteIfExists(resolved);
            Path parent = resolved.getParent();
            if (parent != null && Files.isDirectory(parent)) {
                try (var entries = Files.list(parent)) {
                    if (entries.findAny().isEmpty()) {
                        Files.deleteIfExists(parent);
                    }
                }
            }
        } catch (IOException ignored) {
            // Cleanup failure should not block project deletion in database.
        }
    }

    public Optional<List<String>> readSafeTextLinesFromArchive(String archivePath, String requestedPath) {
        String normalized = normalizeRelativePosixPath(requestedPath);
        if (SecretSanitizer.isExcludedSensitivePath(normalized)) {
            throw new BadRequestException("Access to secret or git-metadata files is forbidden");
        }
        if (archivePath == null || archivePath.isBlank()) {
            return Optional.empty();
        }
        Path resolved = Paths.get(archivePath).toAbsolutePath().normalize();
        if (!resolved.startsWith(storageRoot) || !Files.isRegularFile(resolved)) {
            return Optional.empty();
        }

        final int maxBytes = 512 * 1024;
        try (ZipInputStream zis = new ZipInputStream(Files.newInputStream(resolved))) {
            ZipEntry entry;
            while ((entry = zis.getNextEntry()) != null) {
                if (entry.isDirectory()) {
                    continue;
                }
                String entryPath = stripLeadingDotSlash(entry.getName().replace('\\', '/'));
                if (!entryPath.equals(normalized)) {
                    continue;
                }
                byte[] raw = readBounded(zis, maxBytes);
                if (SecretSanitizer.containsNullByte(raw)) {
                    throw new BadRequestException("Binary file content cannot be displayed as source code");
                }
                String redacted = SecretSanitizer.redact(SecretSanitizer.decodeUtf8(raw));
                List<String> lines = Arrays.asList(redacted.split("\\R", -1));
                return Optional.of(lines);
            }
            return Optional.empty();
        } catch (IOException ex) {
            throw new IllegalStateException("Unable to read file from stored project ZIP archive", ex);
        }
    }

    private static byte[] readBounded(ZipInputStream zis, int maxBytes) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buffer = new byte[4096];
        int total = 0;
        int read;
        while ((read = zis.read(buffer)) != -1) {
            total += read;
            if (total > maxBytes) {
                throw new BadRequestException("Requested source file exceeds 512 KB display limit");
            }
            out.write(buffer, 0, read);
        }
        return out.toByteArray();
    }

    public static String normalizeRelativePosixPath(String requestedPath) {
        if (requestedPath == null || requestedPath.isBlank()) {
            throw new BadRequestException("File path parameter is required");
        }
        String clean = stripLeadingDotSlash(requestedPath.trim().replace('\\', '/'));
        if (clean.isEmpty() || clean.startsWith("/") || (clean.length() >= 2 && clean.charAt(1) == ':')) {
            throw new BadRequestException("Invalid relative file path");
        }
        for (String segment : clean.split("/")) {
            if ("..".equals(segment) || segment.isEmpty()) {
                throw new BadRequestException("Unsafe path segments are not allowed");
            }
        }
        return clean;
    }

    private static String stripLeadingDotSlash(String path) {
        String current = path;
        while (current.startsWith("./")) {
            current = current.substring(2);
        }
        return current;
    }

    private static String sanitizeFilename(String originalFilename) {
        String candidate = originalFilename == null ? "repository.zip" : originalFilename;
        String baseName = Paths.get(candidate).getFileName().toString().trim();
        if (baseName.isEmpty() || !baseName.toLowerCase(Locale.ROOT).endsWith(".zip")) {
            throw new BadRequestException("Uploaded archive must have a .zip extension");
        }
        return baseName.replaceAll("[^A-Za-z0-9._-]", "_");
    }

    private static boolean hasZipSignature(byte[] data) {
        if (data.length < 4 || data[0] != 'P' || data[1] != 'K') {
            return false;
        }
        return (data[2] == 3 && data[3] == 4)
                || (data[2] == 5 && data[3] == 6)
                || (data[2] == 7 && data[3] == 8);
    }

    public record StoredArchive(String filename, String storagePath, long sizeBytes) {}
}
