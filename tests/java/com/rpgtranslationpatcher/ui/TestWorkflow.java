package com.rpgtranslationpatcher.ui;

import com.rpgtranslationpatcher.app.*;
import com.rpgtranslationpatcher.engine.*;
import com.rpgtranslationpatcher.i18n.I18n;
import com.rpgtranslationpatcher.runtime.PythonRunner;
import java.nio.file.*;
import java.util.*;
import java.io.*;

public class TestWorkflow {
    static int checks;
    static void check(boolean value, String name) { if(!value) throw new AssertionError(name); checks++; System.out.println("PASS: "+name); }
    static Path game(Path d) throws IOException { Files.createDirectories(d); Files.writeString(d.resolve("System.json"),"{\"gameTitle\":\"English Game\"}"); Files.writeString(d.resolve("Actors.json"),"[null,{\"name\":\"Bob\"}]"); return d; }
    public static void main(String[] a) throws Exception {
        Locale.setDefault(Locale.SIMPLIFIED_CHINESE);
        Path core = Main.corePath(a); Path root=Files.createTempDirectory("RPG 空格 test ").toRealPath();
        try {
            Path d=game(root.resolve("game one/www/data")); Path b=game(root.resolve("Game.app/Contents/Resources/app.nw/data"));
            check(GameLocator.find(d.getParent().getParent()).equals(List.of(d)),"MV directory");
            check(GameLocator.find(b.getParent().getParent().getParent().getParent()).equals(List.of(b)),"macOS bundle");
            check(GameLocator.find(d).equals(List.of(d)),"direct data");
            game(root.resolve("game one/backup/data")); check(GameLocator.find(root).size()==2,"multiple games; skip backup");
            Path dictionary=root.resolve("translation 中文.json"); Files.writeString(dictionary,"{\"Bob\":\"鲍勃\",\"English Game\":\"英文游戏\"}");
            try { GameLocator.dictionary(d.resolve("Actors.json"),d); throw new AssertionError("accepted data file"); } catch(IOException expected){check(true,"reject game database as dictionary");}
            Files.writeString(d.resolve("Items.json"),""); Files.writeString(d.resolve("Map001.json"),"{broken");
            Path existing=d.getParent().resolve("translate_safe_v3.py"); Files.writeString(existing,"raise Exception('must not execute')");
            String original=Files.readString(d.resolve("Actors.json")); List<String> logs=new ArrayList<>();
            check(PatchService.run(core, d, dictionary, true, EngineRegistry.require(d), logs::add).exitCode()==0,"preview exits normally");
            check(Files.readString(d.resolve("Actors.json")).equals(original) && !Files.exists(d.getParent().resolve("data.before-safe-v3")),"preview leaves original and no backup");
            check(PatchService.run(core, d, dictionary, false, EngineRegistry.require(d), logs::add).exitCode()==0,"apply exits normally");
            check(Files.readString(d.resolve("Actors.json")).contains("鲍勃") && Files.readString(d.resolve("System.json")).contains("英文游戏"),"real V3 translated names and titles");
            check(Files.readString(d.resolve("Items.json")).isEmpty() && Files.readString(d.resolve("Map001.json")).equals("{broken"),"empty and damaged files preserved");
            check(Files.readString(d.getParent().resolve("data.before-safe-v3/Actors.json")).equals(original),"backup intact");
            check(Files.readString(existing).equals("raise Exception('must not execute')"),"existing foreign script intact");
            try(var s=Files.list(d.getParent())) { check(s.noneMatch(p->p.getFileName().toString().startsWith(".translate_safe_v3_")),"temporary script removed"); }
            Files.copy(core.resolve("mv_mz/translate_safe_v3.py"),existing,StandardCopyOption.REPLACE_EXISTING); logs.clear(); check(PatchService.run(core, d, dictionary, true, EngineRegistry.require(d), logs::add).exitCode()==0 && logs.stream().anyMatch(x->x.contains("一致的 V3")),"identical existing V3 reused");
            Path invalid=root.resolve("invalid.json"); Files.writeString(invalid,"[]"); check(PatchService.run(core, d, invalid, true, EngineRegistry.require(d), x->{}).exitCode()!=0,"invalid dictionary reports nonzero exit");
            check(new LicenseManager().check("apply").allowed(),"development license interface");
            check(I18n.language(Locale.JAPAN).equals("ja"), "Japanese locale");
            check(I18n.language(Locale.forLanguageTag("zh-Hant-HK")).equals("zh-Hant"), "Traditional Chinese locale");
            check(I18n.language(Locale.FRANCE).equals("en"), "English fallback");
            Path jp=game(root.resolve("Japanese target/data"));
            Path jd=root.resolve("Japanese.json"); Files.writeString(jd,"{\"Bob\":\"ボブ\",\"English Game\":\"英語のゲーム\"}");
            check(PatchService.run(core, jp, jd, false, EngineRegistry.require(jp), x->{}).exitCode()==0 && Files.readString(jp.resolve("Actors.json")).contains("ボブ") && Files.readString(jp.resolve("System.json")).contains("英語のゲーム"),"English to Japanese real patch");
            System.out.println("Passed "+checks+" checks.");
        } finally { try(var paths=Files.walk(root)){for(Path p:paths.sorted(Comparator.reverseOrder()).toList()) Files.deleteIfExists(p);} }
    }
}
