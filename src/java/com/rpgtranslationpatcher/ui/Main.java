package com.rpgtranslationpatcher.ui;

import com.rpgtranslationpatcher.i18n.I18n;
import com.rpgtranslationpatcher.app.*;
import com.rpgtranslationpatcher.engine.*;
import javax.swing.*;
import javax.swing.border.*;
import java.awt.*;
import java.awt.datatransfer.*;
import java.io.File;
import java.nio.file.*;
import java.util.List;

public class Main extends JPanel {
    private final Path pythonRoot;
    private final LicenseManager licenses = new LicenseManager();
    private Path data, translation;
    private boolean busy, confirming, showLog;
    private EngineAdapter selectedAdapter;

    private boolean copyMode() {
        return selectedAdapter != null && selectedAdapter.writeMode() == EngineAdapter.WriteMode.AUTO_COPY;
    }
    private Path outputFolder;
    private final JTextArea report = new JTextArea(8, 48);
    private final JScrollPane viewport = new JScrollPane();
    private final JButton openFolder = new JButton(I18n.t("打开译版文件夹"));
    private final JButton logToggle = new JButton(I18n.t("查看日志"));
    private final JPanel controls = new JPanel(new FlowLayout(FlowLayout.LEFT));
    private final JLabel drop = new JLabel(I18n.t("请拖入游戏文件夹或归档"), SwingConstants.CENTER);
    private final JLabel details = new JLabel("RPG Maker   XP  /  VX  /  VX Ace  /  MV  /  MZ");
    private final JTextArea log = new JTextArea(12, 60);
    private final JButton choose = new JButton(I18n.t("选择游戏")), preview = new JButton(I18n.t("只读预演")), apply = new JButton(I18n.t("开始汉化")), reset = new JButton(I18n.t("重新选择")), license = new JButton(I18n.t("授权 / 关于"));
    private final JProgressBar progress = new JProgressBar();
    Main(Path pythonRoot) {
        super(new BorderLayout(10,10));
        this.pythonRoot = pythonRoot;
        setBorder(new EmptyBorder(16,16,16,16));
        JPanel top = new JPanel(new BorderLayout(5,5)); top.add(details,BorderLayout.NORTH);
        drop.setOpaque(true); drop.setBackground(new Color(27,27,30)); drop.setForeground(Color.WHITE); drop.setFont(drop.getFont().deriveFont(Font.BOLD, 21f)); drop.setPreferredSize(new Dimension(610,180)); drop.setBorder(new CompoundBorder(new LineBorder(new Color(105,105,110),1),new EmptyBorder(15,15,15,15))); top.add(drop,BorderLayout.CENTER);
        for (JButton b : List.of(choose,preview,apply,openFolder,logToggle,reset,license)) controls.add(b); top.add(controls,BorderLayout.SOUTH); add(top,BorderLayout.NORTH);
        log.setEditable(false); log.setLineWrap(true); log.setWrapStyleWord(true); log.setFont(new Font(Font.MONOSPACED,Font.PLAIN,12)); report.setEditable(false);
        report.setFont(UIManager.getFont("Label.font").deriveFont(15f));
        report.setLineWrap(true);
        report.setWrapStyleWord(true);
        report.setMargin(new Insets(16,16,16,16));
        report.setName("result");
        log.setName("log");
        add(viewport, BorderLayout.CENTER);
        progress.setStringPainted(true); progress.setString(I18n.t("就绪")); add(progress,BorderLayout.SOUTH);
        TransferHandler handler = new TransferHandler() {
            @Override public boolean canImport(TransferSupport s) { return !busy && !confirming && s.isDataFlavorSupported(DataFlavor.javaFileListFlavor); }
            @Override public boolean importData(TransferSupport s) {
                if (!canImport(s)) return false;
                try { Object o = s.getTransferable().getTransferData(DataFlavor.javaFileListFlavor); if (!(o instanceof List<?> list) || list.size()!=1 || !(list.get(0) instanceof File f)) { error(I18n.t("每次请只拖入一个文件或文件夹。")); return false; } accept(f.toPath()); return true; }
                catch(Exception e) { error(e.toString()); return false; }
            }
        };
        drop.setTransferHandler(handler); setTransferHandler(handler);
        choose.addActionListener(e -> pick()); preview.addActionListener(e -> execute(true)); apply.addActionListener(e -> confirmApply());
        logToggle.addActionListener(e -> { showLog = !showLog; refreshView(); });
        openFolder.addActionListener(e -> openOutput());
        reset.addActionListener(e -> resetSelection());
        license.addActionListener(e -> JOptionPane.showMessageDialog(this, licenses.check("about").message()+"\nMac V0.5.2 / Safe V3\n"+I18n.t("授权接口占位，无激活码或加密功能。")+"\n"+I18n.t("核心运行日志目前仍为中文。"), I18n.t("授权 / 关于"),JOptionPane.INFORMATION_MESSAGE));
        refresh();
    }
    private void showFrame() {
        JFrame frame = new JFrame("RPGTranslationPatcher · Mac V0.5.2");
        frame.setDefaultCloseOperation(WindowConstants.DO_NOTHING_ON_CLOSE);
        frame.addWindowListener(new java.awt.event.WindowAdapter() {
            @Override public void windowClosing(java.awt.event.WindowEvent e) {
                if (!busy && !confirming) frame.dispose();
                else if (busy) JOptionPane.showMessageDialog(frame, I18n.t("任务执行中，请等待结束，避免中途写入被终止。"));
            }
        });
        frame.setContentPane(this);
        frame.pack();
        frame.setMinimumSize(new Dimension(Math.max(800,controls.getPreferredSize().width+140),480));
        frame.setLocationRelativeTo(null);
        frame.setVisible(true);
    }
    private void append(String s) { log.append(s+"\n"); log.setCaretPosition(log.getDocument().getLength()); }
    void error(String s) {
        append(I18n.t("错误：") + s);
        JOptionPane.showMessageDialog(this, message(s), I18n.t("错误"), JOptionPane.ERROR_MESSAGE);
    }
    private void resetSelection() {
        data = translation = outputFolder = null;
        selectedAdapter = null;
        showLog = false;
        log.setText("");
        report.setText("");
        progress.setString(I18n.t("就绪"));
        refresh();
    }
    private void refreshView() {
        JTextArea area = copyMode() && !showLog ? report : log;
        if (viewport.getViewport().getView() != area) viewport.setViewportView(area);
        logToggle.setText(I18n.t(showLog ? "收起日志" : "查看日志"));
    }
    private void refresh() {
        String prompt;
        if (data == null) prompt = "请拖入游戏文件夹或归档";
        else if (copyMode() && busy) prompt = "正在生成译版副本…";
        else if (copyMode() && outputFolder != null) prompt = "译版副本已生成";
        else if (copyMode()) prompt = "拖入翻译 JSON，自动生成译版副本";
        else prompt = translation == null ? "请将翻译 JSON 文件拖拽至此" : "已选择翻译字典";
        drop.setText(I18n.t(prompt));
        details.setText(data == null ? "RPG Maker   XP  /  VX  /  VX Ace  /  MV  /  MZ" : GameLocator.label(data));
        details.setToolTipText(details.getText());
        choose.setText(data == null ? I18n.t("选择游戏") : I18n.t("选择翻译 JSON"));
        choose.setEnabled(!busy);
        reset.setEnabled(!busy);
        preview.setVisible(!copyMode());
        apply.setVisible(!copyMode());
        preview.setEnabled(!copyMode() && !busy && translation != null);
        apply.setEnabled(!copyMode() && !busy && translation != null);
        logToggle.setVisible(copyMode());
        openFolder.setVisible(copyMode());
        openFolder.setEnabled(copyMode() && !busy && outputFolder != null);
        progress.setIndeterminate(busy);
        refreshView();
    }
    private void pick() {
        JFileChooser f=new JFileChooser(); f.setFileSelectionMode(data==null?JFileChooser.FILES_AND_DIRECTORIES:JFileChooser.FILES_ONLY);
        if(data!=null) f.setFileFilter(new javax.swing.filechooser.FileNameExtensionFilter(I18n.t("JSON 翻译字典"),"json"));
        if(f.showOpenDialog(this)==JFileChooser.APPROVE_OPTION) accept(f.getSelectedFile().toPath());
    }
    private void accept(Path p) {
        if(busy || confirming) return;
        if(data==null || Files.isDirectory(p) || GameLocator.archive(p)) {
            resetSelection();
            busy=true; refresh(); progress.setString(I18n.t("正在识别游戏…"));
            new SwingWorker<List<Path>,Void>() {
                protected List<Path> doInBackground() throws Exception { return GameLocator.find(p); }
                protected void done() {
                    busy=false; progress.setString(I18n.t("就绪"));
                    try { List<Path> result=get(); if(result.isEmpty()) { error(I18n.t("未找到可识别的游戏数据。请直接选择游戏归档、Data 或 data 目录。")); return; }
                        Path selected=result.get(0); if(result.size()>1) { Object x=JOptionPane.showInputDialog(Main.this,I18n.t("选择正确的引擎和路径"),I18n.t("选择游戏"),JOptionPane.QUESTION_MESSAGE,null,result.toArray(),selected); if(x==null)return; selected=(Path)x; }
                        selectedAdapter = EngineRegistry.require(selected);
                        data = selected;
                        if (copyMode()) report.setText(I18n.t("选择字典后将自动检查并创建译版副本。请预留磁盘空间，原游戏保持不变。"));
                        append(I18n.t("已找到：")+GameLocator.label(data));
                        append(I18n.t("下一步：拖入翻译 JSON。"));
                    } catch(Exception e) { error(e.getCause()==null?e.toString():e.getCause().toString()); } finally { refresh(); }
                }
            }.execute();
        } else {
            translation = outputFolder = null;
            showLog = false;
            if (copyMode()) {
                log.setText("");
                report.setText(I18n.t("选择字典后将自动检查并创建译版副本。请预留磁盘空间，原游戏保持不变。"));
                progress.setString(I18n.t("就绪"));
            }
            refresh();
            try {
                translation=GameLocator.dictionary(p,data);
                append(I18n.t("翻译文件：")+translation);
                refresh();
                // Only copy-producing adapters can apply immediately.
                if (copyMode()) execute(false);
                else confirmApply();
            } catch(Exception e) { error(e.getMessage()); }
        }
    }
    private void confirmApply() {
        if (busy || confirming || translation == null || copyMode()) return;
        String msg = I18n.t("游戏目录：\n") + GameLocator.label(data)
            + I18n.t("\n翻译字典：\n") + translation
            + I18n.t("\n\n开始汉化？V3 会创建或保留 data.before-safe-v3 备份。");
        boolean proceed;
        confirming = true;
        try {
            proceed = askToApply(msg);
        } finally {
            confirming = false;
        }
        if (proceed) execute(false);
    }
    private static JTextArea message(String msg) {
        JTextArea content = new JTextArea(msg, 0, 52);
        content.setEditable(false);
        content.setLineWrap(true);
        content.setWrapStyleWord(true);
        content.setOpaque(false);
        return content;
    }
    boolean askToApply(String msg) {
        return JOptionPane.showConfirmDialog(this, message(msg), I18n.t("确认写入"),
                JOptionPane.YES_NO_OPTION) == JOptionPane.YES_OPTION;
    }
    private void openOutput() {
        if (busy || outputFolder == null) return;
        try {
            if (!Files.isDirectory(outputFolder, LinkOption.NOFOLLOW_LINKS))
                throw new java.io.IOException(outputFolder.toString());
            Desktop.getDesktop().open(outputFolder.toFile());
        } catch (Exception ex) {
            error(I18n.t("请手动打开输出目录。") + "\n" + outputFolder);
        }
    }
    private void showOutput(Path folder, boolean patchOnly, boolean warnings) {
        outputFolder = folder;
        showLog = false;
        String info = I18n.t("译版已写入，原游戏保持不变。") + "\n\n" + folder + "\n\n"
                + I18n.t(patchOnly ? "仅生成了译版数据，请放入另备的游戏副本。" : "请从这个副本启动游戏。");
        if (warnings) info += "\n" + I18n.t("有内容被跳过，详情见日志。");
        report.setText(info);
        report.setCaretPosition(0);
        progress.setString(I18n.t("写入完成"));
    }
    private void failed(String reason) {
        progress.setString(I18n.t("执行失败"));
        if (copyMode()) {
            showLog = false;
            report.setText(reason);
            report.setCaretPosition(0);
        }
        error(reason);
    }
    private void execute(boolean dry) {
        if (busy || confirming || data == null || translation == null || (copyMode() && dry)) return;
        LicenseManager.Status access = licenses.check(dry ? "preview" : "apply");
        if (!access.allowed()) { error(access.message()); return; }
        Path game = data, dict = translation;
        EngineAdapter engine = selectedAdapter;
        boolean automatic = copyMode();
        busy = true;
        if (copyMode()) report.setText(I18n.t("正在检查游戏和翻译字典…"));
        refresh();
        progress.setString(I18n.t(copyMode() ? "正在检查游戏和翻译字典…" : dry ? "只读预演中..." : "汉化中..."));
        new SwingWorker<PatchResult,String>() {
            protected PatchResult doInBackground() throws Exception {
                return PatchService.run(pythonRoot, game, dict, dry, engine, line -> publish(line));
            }
            protected void process(List<String> chunks) {
                StringBuilder lines = new StringBuilder();
                for (String line : chunks) {
                    if (!isDone() && automatic && (line.startsWith("正在复制游戏文件") || line.startsWith("正在生成译版归档"))) {
                        report.setText(I18n.t("正在生成译版副本…"));
                        progress.setString(I18n.t("正在生成译版副本…"));
                    }
                    lines.append(line).append('\n');
                }
                log.append(lines.toString());
                log.setCaretPosition(log.getDocument().getLength());
            }
            protected void done() {
                try {
                    PatchResult result = get();
                    int code = result.exitCode();
                    if (automatic) {
                        if (code == 2) {
                            failed(I18n.t("没有可安全写入的匹配。请核对游戏版本和 JSON 原文，未生成副本。"));
                        } else if (code != 0) {
                            failed(I18n.t("处理未完成，请检查日志。") + (result.problem().isBlank() ? "" : "\n\n" + result.problem()));
                        } else {
                            showOutput(result.folder(), result.patchOnly(), result.warnings());
                        }
                    } else if (code == 0) {
                        progress.setString(I18n.t(dry ? "预演结束" : "执行结束 · 请检查跳过项"));
                        append(I18n.t("核心退出码 0；请检查上述跳过或警告记录。"));
                    } else {
                        failed(I18n.t("核心退出码：") + code + I18n.t("。请检查日志及备份。"));
                    }
                } catch (Exception e) {
                    failed(e.getCause() == null ? e.toString() : e.getCause().toString());
                } finally {
                    busy = false;
                    refresh();
                }
            }
        }.execute();
    }
    public static Path corePath(String[] args) {
        if (args.length > 0) return Path.of(args[0]).toAbsolutePath().normalize();
        try {
            Path jar = Path.of(Main.class.getProtectionDomain().getCodeSource().getLocation().toURI());
            return (Files.isDirectory(jar) ? jar : jar.getParent()).resolve("python");
        } catch (Exception e) { throw new IllegalStateException(e); }
    }
    public static void main(String[] args) { Path pythonRoot=corePath(args); SwingUtilities.invokeLater(()->{try{UIManager.setLookAndFeel(UIManager.getSystemLookAndFeelClassName());}catch(Exception ignored){} JOptionPane.setDefaultLocale(java.util.Locale.getDefault()); new Main(pythonRoot).showFrame();}); }
}
