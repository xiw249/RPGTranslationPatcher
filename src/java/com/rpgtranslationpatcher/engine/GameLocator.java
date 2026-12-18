package com.rpgtranslationpatcher.engine;

import com.rpgtranslationpatcher.i18n.I18n;
import java.io.IOException;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;

public final class GameLocator {
    private static final Set<String> EXCLUDED = Set.of("node_modules", "__macosx", "save", "saves", "img", "audio", "fonts", "movies", "js", "locales");

    public static boolean archive(Path p) {
        return EngineRegistry.all().stream().anyMatch(a -> a.isArchive(p));
    }

    public static String engine(Path p) {
        return EngineRegistry.detect(p).map(EngineRegistry.Match::name).orElse("");
    }

    public static String label(Path p) {
        return "RPG Maker " + engine(p) + "  ·  " + p;
    }

    public static List<Path> find(Path root) throws IOException {
        Path r = root.toRealPath();
        if (archive(r)) return List.of(r);
        if (!Files.isDirectory(r)) throw new IOException(I18n.t("请拖入游戏文件夹或 .app，而不是普通文件。"));
        Set<Path> found = new HashSet<>();
        for (EngineAdapter adapter : EngineRegistry.all()) {
            for (String hint : adapter.directoryHints()) {
                Path p = r.resolve(hint).normalize();
                if (!adapter.identify(p).isEmpty() && p.toRealPath().startsWith(r)) found.add(p.toRealPath());
            }
        }
        Files.walkFileTree(r, EnumSet.noneOf(FileVisitOption.class), 8, new SimpleFileVisitor<Path>() {
            int visited;
            @Override public FileVisitResult visitFile(Path p, BasicFileAttributes a) {
                if (a.isRegularFile() && archive(p)) found.add(p);
                return FileVisitResult.CONTINUE;
            }
            @Override public FileVisitResult preVisitDirectory(Path p, BasicFileAttributes a) throws IOException {
                if (++visited > 10000) throw new IOException(I18n.t("扫描目录过多，请拖入更具体的游戏文件夹或 data 文件夹。"));
                String n = p.getFileName() == null ? "" : p.getFileName().toString().toLowerCase(Locale.ROOT);
                if (!p.equals(r) && (EXCLUDED.contains(n) || n.startsWith(".") || n.contains(" [patched]") || n.contains(" [patch only]") || n.contains("before-safe") || n.contains("backup"))) return FileVisitResult.SKIP_SUBTREE;
                if (!engine(p).isEmpty()) { found.add(p.toRealPath()); return FileVisitResult.SKIP_SUBTREE; }
                return FileVisitResult.CONTINUE;
            }
            @Override public FileVisitResult visitFileFailed(Path p, IOException e) { return FileVisitResult.CONTINUE; }
        });
        // A packed game takes precedence only over loose data of the same adapter.
        for (EngineAdapter adapter : EngineRegistry.all()) {
            if (!adapter.preferArchive()) continue;
            Set<Path> packed = new HashSet<>();
            for (Path p : found) if (adapter.isArchive(p)) packed.add(p.getParent());
            found.removeIf(p -> Files.isDirectory(p) && packed.contains(p.getParent())
                    && EngineRegistry.detect(p).map(m -> m.adapter() == adapter).orElse(false));
        }
        return found.stream().sorted(Comparator.comparingInt((Path p) -> r.relativize(p).getNameCount()).thenComparing(Path::toString)).toList();
    }
    public static Path dictionary(Path path, Path data) throws IOException {
        Path p = path.toRealPath();
        if (!Files.isRegularFile(p) || !p.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".json")) throw new IOException(I18n.t("请选择翻译字典 JSON 文件。"));
        if (p.startsWith(data.toRealPath())) throw new IOException(I18n.t("翻译字典必须在 data 文件夹之外。"));
        return p;
    }
}
