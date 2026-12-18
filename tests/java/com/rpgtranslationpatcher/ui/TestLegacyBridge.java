package com.rpgtranslationpatcher.ui;

import com.rpgtranslationpatcher.app.*;
import com.rpgtranslationpatcher.engine.*;
import com.rpgtranslationpatcher.i18n.I18n;
import com.rpgtranslationpatcher.runtime.PythonRunner;
import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/** End-to-end checks through the Swing application's locator and process runner. */
public class TestLegacyBridge {
    private static int checks;
    private static void check(boolean ok, String context) {
        if (!ok) throw new AssertionError(context);
        checks++;
        System.out.println("PASS: " + context);
    }
    public static void main(String[] args) throws Exception {
        Path core = Main.corePath(args);
        Path project = Path.of("tests/python").toAbsolutePath();
        Path temp = Files.createTempDirectory("RPG 项目 test ").toRealPath();
        try {
            Path dir = temp.resolve("旧版ゲーム");
            List<String> fixture = new ArrayList<>(PythonRunner.python());
            fixture.addAll(List.of("-X","utf8","-B","-c",
                "import sys,test_rgss as t; from pathlib import Path; " +
                "t.make_game(sys.argv[1]); Path(sys.argv[2]).write_bytes(t.archive1(t.fixture(True)))",
                dir.toString(),temp.resolve("expected").toString()));
            check(new ProcessBuilder(fixture).directory(project.toFile()).inheritIO().start().waitFor()==0,
                "generated isolated VX fixture");
            Path vx = dir.resolve("Game.rgss2a");
            Path dict = dir.resolve("汉化 字典.json");
            byte[] original = Files.readAllBytes(vx);
            check(GameLocator.find(dir).equals(List.of(vx)), "detect VX without data folder");
            check(GameLocator.find(vx).equals(List.of(vx)), "direct archive selection");
            check(GameLocator.engine(vx).equals("VX"), "VX identification");
            List<String> log = new ArrayList<>();
            int status = PatchService.run(core, vx, dict, true, EngineRegistry.require(vx), log::add).exitCode();
            check(status == 0 && log.stream().anyMatch(v->v.contains("2 个文件 / 4 处")), "preview counts");
            Path copy = dir.resolveSibling(dir.getFileName() + " [Patched]");
            check(!Files.exists(copy), "preview doesn't create game copy");
            check(PatchService.run(core, vx, dict, false, EngineRegistry.require(vx), log::add).exitCode()==0, "apply the same JSON from Java");
            check(Files.mismatch(copy.resolve(vx.getFileName()),temp.resolve("expected"))==-1,
                "output bytes match independently generated reference");
            check(Arrays.equals(original, Files.readAllBytes(vx)), "original unchanged");
            check(GameLocator.find(temp).equals(List.of(vx)), "ignore generated copy during scan");
            Files.writeString(dict,"{\"Not here\":\"无匹配\"}",StandardCharsets.UTF_8);
            check(PatchService.run(core, vx, dict, true, EngineRegistry.require(vx), log::add).exitCode()==2, "no-match exit code");
            Path loose = Files.createDirectories(dir.resolve("Data"));
            Files.write(loose.resolve("System.rvdata"),new byte[]{4,8,48});
            check(GameLocator.find(dir).equals(List.of(vx)), "prefer archive when both are present");
            Files.delete(vx);
            check(GameLocator.find(dir).equals(List.of(loose)), "detect loose VX data");
            for (String[] pair : new String[][]{{"rgssad","XP"},{"RGSS3A","VX Ace"}}) {
                Path file = Files.createFile(dir.resolve("Game."+pair[0]));
                check(GameLocator.engine(file).equals(pair[1]), "detect "+pair[1]);
            }
            System.out.println("Passed " + checks + " checks.");
        } finally {
            try (var paths = Files.walk(temp)) {
                for (Path p : paths.sorted(Comparator.reverseOrder()).toList()) Files.deleteIfExists(p);
            }
        }
    }
}
