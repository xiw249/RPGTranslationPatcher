package com.rpgtranslationpatcher.runtime;

import com.rpgtranslationpatcher.i18n.I18n;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.function.Consumer;

public final class PythonRunner {
    public static List<String> python() throws IOException, InterruptedException {
        List<List<String>> candidates = new ArrayList<>();
        String override = System.getenv("RPG_PYTHON");
        if (override != null && !override.isBlank()) candidates.add(List.of(override));
        if (System.getProperty("os.name").toLowerCase(Locale.ROOT).contains("win")) candidates.add(List.of("py", "-3"));
        else for (String s : List.of("/opt/homebrew/bin/python3", "/usr/local/bin/python3")) if (Files.isExecutable(Path.of(s))) candidates.add(List.of(s));
        candidates.add(List.of("python3")); candidates.add(List.of("python"));
        for (List<String> c : candidates) {
            List<String> args = new ArrayList<>(c); args.addAll(List.of("-I","-c", "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"));
            try {
                Process p = new ProcessBuilder(args).redirectErrorStream(true).redirectOutput(ProcessBuilder.Redirect.DISCARD).directory(new File(System.getProperty("user.home"))).start();
                if (p.waitFor(8, java.util.concurrent.TimeUnit.SECONDS)) { if (p.exitValue() == 0) return c; }
                else p.destroyForcibly();
            } catch (IOException ignored) {}
        }
        throw new IOException(I18n.t("未找到可运行的 Python 3.10+。请检查 python3 或设置 RPG_PYTHON；若位于文稿目录，请检查终端权限。"));
    }
    public static int launch(List<String> args, Path cwd, Consumer<String> log)
            throws IOException, InterruptedException {
        Process child = new ProcessBuilder(args).directory(cwd.toFile()).redirectErrorStream(true).start();
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(child.getInputStream(), StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) log.accept(line);
            return child.waitFor();
        } finally {
            if (child.isAlive()) child.destroyForcibly();
        }
    }
}
