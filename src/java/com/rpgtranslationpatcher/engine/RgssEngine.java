package com.rpgtranslationpatcher.engine;

import com.rpgtranslationpatcher.i18n.I18n;
import com.rpgtranslationpatcher.runtime.PythonRunner;

import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import java.util.function.Consumer;

final class RgssEngine implements EngineAdapter {
    @Override public WriteMode writeMode() { return WriteMode.AUTO_COPY; }
    @Override public boolean preferArchive() { return true; }
    private static final Map<String,String> FORMATS = Map.of(
        ".rgssad", "XP", ".rgss2a", "VX", ".rgss3a", "VX Ace",
        ".rxdata", "XP", ".rvdata", "VX", ".rvdata2", "VX Ace");

    private static String ext(Path p) {
        if (p.getFileName() == null) return "";
        String name = p.getFileName().toString().toLowerCase(Locale.ROOT);
        int dot = name.lastIndexOf('.');
        return dot == -1 ? "" : name.substring(dot);
    }

    @Override public boolean isArchive(Path p) {
        return Set.of(".rgssad", ".rgss2a", ".rgss3a").contains(ext(p))
            && Files.isRegularFile(p, LinkOption.NOFOLLOW_LINKS);
    }

    @Override public String identify(Path p) {
        if (isArchive(p)) return FORMATS.get(ext(p));
        if (p.getFileName() == null || !p.getFileName().toString().equalsIgnoreCase("Data")
                || !Files.isDirectory(p, LinkOption.NOFOLLOW_LINKS)) return "";
        try (var files = Files.list(p)) {
            return files.filter(f -> Files.isRegularFile(f, LinkOption.NOFOLLOW_LINKS)
                    && f.getFileName().toString().matches("(?i)(System|Actors|CommonEvents|Map[0-9]+|Items|Skills)\\.(rxdata|rvdata2?)"))
                .map(f -> FORMATS.get(ext(f))).findFirst().orElse("");
        } catch (IOException ignored) { return ""; }
    }


    @Override public PatchResult patch(Path pythonRoot, Path target, Path dictionary, boolean preview,
                                      Consumer<String> log) throws IOException, InterruptedException {
        Path script = pythonRoot.resolve("rgss/rgss_patch.py");
        if (!Files.isRegularFile(script)) throw new IOException(I18n.t("缺少内置核心：") + script);
        List<String> args = new ArrayList<>(PythonRunner.python());
        args.addAll(List.of("-I", "-X", "utf8", "-B", "-u", script.toString(),
                target.toString(), dictionary.toString(), preview ? "--dry-run" : "--apply"));
        if (!preview) args.add("--ui-result");
        Report report = new Report();
        int status = PythonRunner.launch(args, Path.of(System.getProperty("user.home")), line -> {
            if (line.startsWith("RPGTP-OUTPUT ")) {
                report.output = line.substring("RPGTP-OUTPUT ".length());
                return;
            }
            if (line.startsWith("停止：")) report.problem = line;
            if (line.startsWith("警告：") || line.startsWith("保守跳过：")) report.warnings = true;
            log.accept(line);
        });
        if (status != 0 || preview) return new PatchResult(status, null, false, report.warnings, report.problem);
        return report.verify(target);
    }

    private static final class Report {
        String output = "", problem = "";
        boolean warnings;

        PatchResult verify(Path target) throws IOException {
            String error = I18n.t("无法确认副本位置，请检查日志。");
            Path folder;
            try {
                folder = Path.of(new String(Base64.getDecoder().decode(output), java.nio.charset.StandardCharsets.UTF_8));
            } catch (IllegalArgumentException e) {
                throw new IOException(error, e);
            }
            boolean patchOnly = target.getParent().equals(folder.getParent());
            if (!folder.isAbsolute() || !folder.normalize().equals(folder) || folder.getParent() == null
                    || (!patchOnly && !folder.getParent().equals(target.getParent().getParent()))
                    || !Files.isDirectory(folder, LinkOption.NOFOLLOW_LINKS)
                    || !Files.exists(folder.resolve(target.getFileName()), LinkOption.NOFOLLOW_LINKS))
                throw new IOException(error);
            return new PatchResult(0, folder, patchOnly, warnings, "");
        }
    }
}
