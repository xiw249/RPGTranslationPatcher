package com.rpgtranslationpatcher.engine;

import java.io.IOException;
import java.nio.file.Path;
import java.util.List;
import java.util.function.Consumer;

/** One implementation per data format family. Detection must be read-only. */
public interface EngineAdapter {
    enum WriteMode { CONFIRM_IN_PLACE, AUTO_COPY }

    /** Return the engine label for a valid target, or an empty string if unsupported. */
    String identify(Path target);
    WriteMode writeMode();
    default boolean isArchive(Path path) { return false; }
    default boolean preferArchive() { return false; }
    default List<String> directoryHints() { return List.of(); }

    /** AUTO_COPY must leave the original untouched and return a verified output directory. */
    PatchResult patch(Path pythonRoot, Path target, Path dictionary, boolean preview, Consumer<String> log)
            throws IOException, InterruptedException;
}
