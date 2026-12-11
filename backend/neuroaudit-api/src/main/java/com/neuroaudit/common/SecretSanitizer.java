package com.neuroaudit.common;

import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Guards displayed repository evidence against secret-file exposure and inline credential leaks. */
public final class SecretSanitizer {

    private static final Set<String> EXCLUDED_DIRS = Set.of(
            ".git", ".svn", ".hg", ".ssh", ".aws");

    private static final Set<String> SECRET_FILENAMES = Set.of(
            ".env", ".npmrc", ".pypirc", ".netrc", ".htpasswd",
            "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
            "credentials.json", "service-account.json",
            "secrets.json", "secrets.yml", "secrets.yaml", "secrets.properties",
            "vault.yml", "vault.yaml");

    private static final Set<String> SECRET_EXTENSIONS = Set.of(
            ".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".der");

    private static final Set<String> CONFIG_EXTENSIONS = Set.of(
            ".json", ".yml", ".yaml", ".properties", ".toml", ".ini", ".xml");

    private static final Pattern SECRET_CONFIG_STEM = Pattern.compile(
            "(?:^|[._-])(secret|secrets|credential|credentials|service[-_]?account)(?:[._-]|$)",
            Pattern.CASE_INSENSITIVE);

    private static final Pattern PEM_BLOCK = Pattern.compile(
            "-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
            Pattern.DOTALL);

    private static final Pattern[] KNOWN_TOKENS = {
        Pattern.compile("AIza[0-9A-Za-z_-]{20,}"),
        Pattern.compile("AKIA[0-9A-Z]{16}"),
        Pattern.compile("ghp_[0-9A-Za-z]{20,}"),
        Pattern.compile("github_pat_[0-9A-Za-z_]{20,}"),
        Pattern.compile("xox[baprs]-[0-9A-Za-z-]{10,}"),
        Pattern.compile("\\bsk-[A-Za-z0-9_-]{20,}\\b")
    };

    private static final Pattern BEARER_PATTERN = Pattern.compile(
            "(?i)((?:authorization\\s*[:=]\\s*['\"]?|)\\b(?:bearer|basic)\\s+)([A-Za-z0-9._~+/=-]{8,})");

    private static final Pattern URI_PASSWORD_PATTERN = Pattern.compile(
            "(://[^:\\s/@]+:)([^@\\s/]+)(@)");

    private static final Pattern KV_SECRET_PATTERN = Pattern.compile(
            "(?i)(\\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?key|private[_-]?key|client[_-]?secret|jwt[_-]?secret|auth[_-]?token)\\b\\s*[:=]\\s*)(['\"]?)([^\\s'\"#,};()]+)\\2");

    private SecretSanitizer() {}

    public static boolean isExcludedSensitivePath(String normalizedPosixPath) {
        String[] parts = normalizedPosixPath.split("/");
        for (int i = 0; i < parts.length - 1; i++) {
            if (EXCLUDED_DIRS.contains(parts[i].toLowerCase(Locale.ROOT))) {
                return true;
            }
        }
        String fileName = parts[parts.length - 1].toLowerCase(Locale.ROOT);
        if (EXCLUDED_DIRS.contains(fileName) || SECRET_FILENAMES.contains(fileName)) {
            return true;
        }
        if (fileName.startsWith(".env.")
                || fileName.startsWith("id_rsa.")
                || fileName.startsWith("id_dsa.")
                || fileName.startsWith("id_ecdsa.")
                || fileName.startsWith("id_ed25519.")) {
            return true;
        }
        int dotIdx = fileName.lastIndexOf('.');
        if (dotIdx >= 0) {
            String ext = fileName.substring(dotIdx);
            if (SECRET_EXTENSIONS.contains(ext)) {
                return true;
            }
            String stem = fileName.substring(0, dotIdx);
            if (CONFIG_EXTENSIONS.contains(ext) && SECRET_CONFIG_STEM.matcher(stem).find()) {
                return true;
            }
        }
        return false;
    }

    public static String redact(String text) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        String result = PEM_BLOCK.matcher(text).replaceAll("REDACTED_PRIVATE_KEY");
        for (Pattern pat : KNOWN_TOKENS) {
            result = pat.matcher(result).replaceAll("REDACTED_TOKEN");
        }
        result = BEARER_PATTERN.matcher(result).replaceAll("$1REDACTED_SECRET");
        result = URI_PASSWORD_PATTERN.matcher(result).replaceAll("$1REDACTED_SECRET$3");

        Matcher kvMatcher = KV_SECRET_PATTERN.matcher(result);
        StringBuilder sb = new StringBuilder();
        while (kvMatcher.find()) {
            String prefix = kvMatcher.group(1);
            String quote = kvMatcher.group(2);
            String val = kvMatcher.group(3);
            String lower = val.toLowerCase(Locale.ROOT);
            if (val.startsWith("${")
                    || val.startsWith("<")
                    || lower.equals("null")
                    || lower.equals("none")
                    || lower.equals("true")
                    || lower.equals("false")
                    || lower.equals("changeme")
                    || val.length() < 4) {
                kvMatcher.appendReplacement(sb, Matcher.quoteReplacement(kvMatcher.group(0)));
            } else {
                kvMatcher.appendReplacement(
                        sb, Matcher.quoteReplacement(prefix + quote + "REDACTED_SECRET" + quote));
            }
        }
        kvMatcher.appendTail(sb);
        return sb.toString();
    }

    public static boolean containsNullByte(byte[] bytes) {
        for (byte b : bytes) {
            if (b == 0) {
                return true;
            }
        }
        return false;
    }

    public static String decodeUtf8(byte[] bytes) {
        return new String(bytes, StandardCharsets.UTF_8);
    }
}
