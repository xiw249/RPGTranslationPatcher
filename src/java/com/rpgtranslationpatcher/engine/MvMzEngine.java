package com.rpgtranslationpatcher.engine;

import com.rpgtranslationpatcher.i18n.I18n;
import com.rpgtranslationpatcher.runtime.PythonRunner;

import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import java.util.function.Consumer;

final class MvMzEngine implements EngineAdapter {
    @Override public WriteMode writeMode() { return WriteMode.CONFIRM_IN_PLACE; }
    @Override public String identify(Path p) { return isData(p) ? "MV / MZ" : ""; }
    @Override public List<String> directoryHints() {
        return List.of(".", "data", "www/data", "app/data", "app/www/data", "Contents/Resources/app/data", "Contents/Resources/app/www/data", "Contents/Resources/app.nw/data", "Contents/Resources/app.nw/www/data");
    }
    private boolean isData(Path p) {
        return p.getFileName() != null && p.getFileName().toString().equals("data")
            && Files.isDirectory(p, LinkOption.NOFOLLOW_LINKS) && Files.isRegularFile(p.resolve("System.json"))
            && List.of("Actors.json", "MapInfos.json", "CommonEvents.json").stream().anyMatch(n -> Files.isRegularFile(p.resolve(n)));
    }

    @Override public PatchResult patch(Path pythonRoot, Path verifiedData, Path dict, boolean preview,
                                      Consumer<String> log) throws IOException, InterruptedException {
        Path core = pythonRoot.resolve("mv_mz/translate_safe_v3.py");
        if (!Files.isRegularFile(core)) throw new IOException(I18n.t("缺少内置核心：") + core);
        List<String> cmd = new ArrayList<>(PythonRunner.python());
        Path parent = verifiedData.getParent();
        Path existing = parent.resolve("translate_safe_v3.py");
        Path script = null; boolean temporary = false;
        try {
            if (Files.isRegularFile(existing, LinkOption.NOFOLLOW_LINKS) && Files.mismatch(core, existing) == -1) {
                script = existing; log.accept(I18n.t("使用游戏目录中与内置核心一致的 V3。"));
            } else {
                script = Files.createTempFile(parent, ".translate_safe_v3_", ".py"); temporary = true;
                Files.copy(core, script, StandardCopyOption.REPLACE_EXISTING);
                log.accept(I18n.t("使用临时内置 V3；不覆盖游戏目录中的现有脚本。"));
            }
            cmd.addAll(List.of("-I", "-X", "utf8", "-B", "-u", script.toString(), dict.toString()));
            if (preview) cmd.add("--dry-run");

            log.accept(I18n.t("游戏数据：") + verifiedData); log.accept(I18n.t("翻译字典：") + dict);
            return PatchResult.status(PythonRunner.launch(cmd, parent, log));
        } finally { if (temporary && script != null) try { Files.deleteIfExists(script); } catch (IOException e) { log.accept(I18n.t("临时脚本清理失败：") + script); } }
    }

}
