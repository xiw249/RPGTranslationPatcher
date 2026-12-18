package com.rpgtranslationpatcher.engine;

import java.nio.file.Path;

/** Exit 0 for success, 2 for no safe matches in copy mode. */
public record PatchResult(int exitCode, Path folder, boolean patchOnly, boolean warnings, String problem) {
    public static PatchResult status(int code) { return new PatchResult(code, null, false, false, ""); }
}
