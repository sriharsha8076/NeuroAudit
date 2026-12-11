package com.neuroaudit.ingestion;

import com.neuroaudit.common.ApiExceptions.BadRequestException;
import com.neuroaudit.common.AppProperties;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Locale;
import java.util.UUID;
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
