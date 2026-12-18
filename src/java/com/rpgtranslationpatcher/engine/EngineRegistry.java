package com.rpgtranslationpatcher.engine;

import com.rpgtranslationpatcher.i18n.I18n;

import java.io.IOException;
import java.nio.file.Path;
import java.util.List;
import java.util.Optional;

/** Only explicitly registered, bundled adapters are used. First match wins. */
public final class EngineRegistry {
    private EngineRegistry() {}
    private static final List<EngineAdapter> ADAPTERS = List.of(new MvMzEngine(), new RgssEngine());
    public record Match(EngineAdapter adapter, String name) {}
    public static List<EngineAdapter> all() { return ADAPTERS; }
    public static Optional<Match> detect(Path target) {
        for (EngineAdapter adapter : ADAPTERS) {
            String label = adapter.identify(target);
            if (!label.isEmpty()) return Optional.of(new Match(adapter, label));
        }
        return Optional.empty();
    }
    public static EngineAdapter require(Path target) throws IOException {
        return detect(target).orElseThrow(() -> new IOException(I18n.t("游戏 data 目录已失效。"))).adapter();
    }
}
