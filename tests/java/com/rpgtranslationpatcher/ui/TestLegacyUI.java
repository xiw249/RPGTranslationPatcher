package com.rpgtranslationpatcher.ui;

import com.rpgtranslationpatcher.app.*;
import com.rpgtranslationpatcher.engine.*;
import com.rpgtranslationpatcher.i18n.I18n;
import com.rpgtranslationpatcher.runtime.PythonRunner;
import javax.swing.*;
import java.awt.Component;
import java.awt.Container;
import java.awt.datatransfer.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;

/** Exercise real Swing drop events, SwingWorkers and Python. Stub only native modal responses. */
public class TestLegacyUI {
    private static int checks;
    private static void check(boolean ok, String label) {
        if (!ok) throw new AssertionError(label);
        System.out.println("PASS: " + label);
        checks++;
    }
    private static <T> T edt(Callable<T> f) throws Exception {
        FutureTask<T> task = new FutureTask<>(f);
        SwingUtilities.invokeAndWait(task);
        return task.get();
    }
    static class Panel extends Main {
        final BlockingQueue<String> events = new LinkedBlockingQueue<>();
        Panel(Path core) { super(core); }
        @Override boolean askToApply(String text) {
            events.add("CONFIRM " + text);
            return false;
        }
        @Override void error(String s) { events.add("ERROR " + s); }
        String next() throws Exception {
            String e = events.poll(20, TimeUnit.SECONDS);
            if (e == null) throw new AssertionError("Timeout waiting for dialog");
            return e;
        }
        boolean drop(Path path) throws Exception {
            Transferable file = new Transferable() {
                public DataFlavor[] getTransferDataFlavors() {return new DataFlavor[]{DataFlavor.javaFileListFlavor};}
                public boolean isDataFlavorSupported(DataFlavor f) {return DataFlavor.javaFileListFlavor.equals(f);}
                public Object getTransferData(DataFlavor f) {return List.of(path.toFile());}
            };
            return edt(() -> getTransferHandler().importData(new TransferHandler.TransferSupport(this,file)));
        }
        JButton button(Container parent, String name) {
            for (Component c : parent.getComponents()) {
                if (c instanceof JButton b && name.equals(b.getText())) return b;
                if (c instanceof Container nested) {
                    JButton b = button(nested, name);
                    if (b != null) return b;
                }
            }
            return null;
        }
        JButton open() { return button(this, "打开译版文件夹"); }
        JTextArea visibleText() {
            for (Component c : getComponents())
                if (c instanceof JScrollPane area) return (JTextArea) area.getViewport().getView();
            throw new AssertionError("Missing display");
        }
        String shown() throws Exception { return edt(() -> visibleText().getText()); }
        void click(String name) throws Exception {
            edt(() -> {button(this,name).doClick();return null;});
        }
        void waitIdle() throws Exception {
            for (int i=0; i<1000; i++) {
                if (edt(() -> button(this, "重新选择").isEnabled())) return;
                Thread.sleep(20);
            }
            throw new AssertionError("UI did not settle");
        }
    }
    public static void main(String[] args) throws Exception {
        Locale.setDefault(Locale.SIMPLIFIED_CHINESE);
        Path core = Main.corePath(args);
        Path root = Files.createTempDirectory("RPG UI 空格 ").toRealPath();
        try {
            Path game = root.resolve("测试 VX");
            Path vx = game.resolve("Game.rgss2a");
            Path dict = game.resolve("汉化 字典.json");
            Path copy = root.resolve("测试 VX [Patched]");
            Path expected = root.resolve("expected");
            List<String> fixture = new ArrayList<>(PythonRunner.python());
            fixture.addAll(List.of("-X","utf8","-B","-c",
                "import sys,test_rgss as t; from pathlib import Path; t.make_game(sys.argv[1]); Path(sys.argv[2]).write_bytes(t.archive1(t.fixture(True)))",
                game.toString(), expected.toString()));
            check(new ProcessBuilder(fixture).directory(Path.of("tests/python").toAbsolutePath().toFile()).inheritIO().start().waitFor()==0, "VX game fixture");
            byte[] original = Files.readAllBytes(vx);
            Panel ui = edt(() -> new Panel(core));
            check(ui.drop(game), "drop full game folder");
            ui.waitIdle();
            check(edt(() -> !ui.button(ui, "只读预演").isVisible() && !ui.button(ui, "开始汉化").isVisible()
                  && !ui.open().isEnabled()) && ui.shown().contains("自动检查"), "legacy explains automatic copy and hides preview");
            check(ui.drop(dict), "drop translation");
            ui.waitIdle();
            check(ui.events.isEmpty() && edt(() -> ui.open().isEnabled()), "success needs no modal interaction");
            check(ui.shown().contains(copy.toString()) && !ui.shown().contains("扫描 ") && ui.shown().contains("跳过"),
                  "path and skip notice visible without preview details");
            check(Files.mismatch(copy.resolve(vx.getFileName()), expected)==-1, "translated archive matches independent reference");
            ui.click("查看日志");
            String log = ui.shown();
            check(log.contains("2 个文件 / 4 处") && log.split("扫描 ",-1).length==2 && !log.contains("预演结束")
                  && !log.contains("RPGTP-OUTPUT"), "one scan, optional log, no machine records");
            ui.click("收起日志");
            check(ui.shown().contains(copy.toString()),"report restored");
            ui.drop(dict);
            ui.waitIdle();
            check(ui.events.isEmpty() && ui.shown().contains(copy+" 2") &&
                  Files.mismatch(root.resolve("测试 VX [Patched] 2/Game.rgss2a"), expected)==-1, "repeat safely creates numbered copy");
            Path unmatched = root.resolve("none.json");
            Files.writeString(unmatched, "{\"no matching text\":\"无\"}");
            ui.drop(unmatched);
            ui.waitIdle();
            check(ui.next().startsWith("ERROR 没有可安全写入") && ui.events.isEmpty() &&
                  edt(() -> !ui.open().isEnabled()) && !ui.shown().contains(copy.toString()),
                  "zero matches shows one alert and clears stale output");
            Path broken = root.resolve("bad.json");
            Files.writeString(broken, "{");
            ui.drop(broken);
            ui.waitIdle();
            check(ui.next().startsWith("ERROR ") && ui.shown().contains("停止："), "invalid JSON reports failure");
            Files.createSymbolicLink(game.resolve("unsafe-link"), root);
            ui.drop(dict);
            ui.waitIdle();
            check(ui.next().startsWith("ERROR ") && ui.shown().contains("符号链接"), "copy failure shows specific error");
            check(!Files.exists(root.resolve("测试 VX [Patched] 3")), "no output left by failed jobs");
            Path lone = root.resolve("Lone.rgss2a");
            Files.copy(vx,lone);
            ui.drop(lone);
            ui.waitIdle();
            ui.drop(dict);
            ui.waitIdle();
            check(ui.events.isEmpty() && ui.shown().contains("仅生成了译版数据") &&
                  ui.shown().contains(root.resolve("Lone [Patch only]").toString()), "archive-only output labeled separately");
            check(Arrays.equals(original, Files.readAllBytes(vx)), "source archive unchanged");
            for (String ext : List.of(".rgssad", ".rgss3a", ".rvdata")) {
                Path sub = root.resolve("extra_" + ext);
                List<String> extra = new ArrayList<>(PythonRunner.python());
                extra.addAll(List.of("-X","utf8","-B","-c",
                    "import sys,test_rgss as t; from pathlib import Path; d=Path(sys.argv[1]); ext=sys.argv[2]\n" +
                    "if ext=='.rvdata':\n (d/'Data').mkdir(parents=True); (d/'Game.ini').touch(); (d/'Data/Actors.rvdata').write_bytes(t.fixture()[0][1])\n" +
                    "else: t.make_game(d, ext)", sub.toString(), ext));
                if(new ProcessBuilder(extra).directory(Path.of("tests/python").toAbsolutePath().toFile()).inheritIO().start().waitFor()!=0)
                    throw new AssertionError("Cannot make extra fixture");
                ui.drop(sub);
                ui.waitIdle();
                ui.drop(dict);
                ui.waitIdle();
                Path out = root.resolve(sub.getFileName()+" [Patched]");
                String path = ext.equals(".rvdata") ? "Data/Actors.rvdata" : "Game"+ext;
                check(ui.events.isEmpty() && ui.shown().contains(out.toString()) && Files.mismatch(sub.resolve(path),out.resolve(path))!=-1,
                    "auto-write to separate folder: " + ext);
            }
            Path mv = TestWorkflow.game(root.resolve("other/data"));
            ui.drop(mv);
            ui.waitIdle();
            ui.drop(dict);
            ui.waitIdle();
            check(ui.next().startsWith("CONFIRM ") && !Files.exists(mv.getParent().resolve("data.before-safe-v3"))
                  && edt(() -> ui.button(ui, "只读预演").isVisible() && !ui.open().isVisible()), "MV/MZ still requires confirmation");
            try {
                PatchService.run(core, mv, dict, false, EngineRegistry.require(vx), x -> {});
                throw new AssertionError("Automatic fallback to MV");
            } catch(java.io.IOException expectedError) {
                check(!Files.exists(mv.getParent().resolve("data.before-safe-v3")), "stale legacy path cannot write MV/MZ");
            }
            ui.click("重新选择");
            check(ui.shown().isEmpty() && ui.events.isEmpty(), "reset clears previous status");
            System.out.println("Passed " + checks + " checks.");
        } finally {
            try (var paths = Files.walk(root)) {
                for (Path p : paths.sorted(Comparator.reverseOrder()).toList()) Files.deleteIfExists(p);
            }
        }
    }
}
