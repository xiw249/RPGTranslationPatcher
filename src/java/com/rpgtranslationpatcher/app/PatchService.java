package com.rpgtranslationpatcher.app;

import com.rpgtranslationpatcher.engine.*;
import com.rpgtranslationpatcher.i18n.I18n;

import java.io.IOException;
import java.nio.file.Path;
import java.util.function.Consumer;

public final class PatchService {
    private PatchService() {}

    /** Recheck the selected adapter before starting, so a directory change cannot switch write modes. */
    public static PatchResult run(Path pythonRoot, Path game, Path dictionary, boolean preview,
                                  EngineAdapter selected, Consumer<String> log)
            throws IOException, InterruptedException {
        Path current = game.toRealPath();
        if (EngineRegistry.require(current) != selected)
            throw new IOException(I18n.t("游戏 data 目录已失效。"));
        Path dict = GameLocator.dictionary(dictionary, current);
        PatchResult result = selected.patch(pythonRoot, current, dict, preview, log);
        if (!preview && selected.writeMode() == EngineAdapter.WriteMode.AUTO_COPY
                && result.exitCode() == 0 && result.folder() == null)
            throw new IOException(I18n.t("无法确认副本位置，请检查日志。"));
        return result;
    }
}
