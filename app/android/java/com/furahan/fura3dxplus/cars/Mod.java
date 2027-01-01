package com.furahan.fura3dxplus.cars;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * What of a chosen folder is copied for the converter: its cars, and of each only what convert.py, acdata.py, sound.py, runner.py and app.py read. A mod has
 * gigabytes they never open. A new file they read has to be named in car() too. (Nothing of Android's in here, so it runs on a PC as well.)
 */
final class Mod {
    /** app.py's DEEP and convert.py's MAX_PAINTS */
    private static final int DEEP = 6, PAINTS = 12;

    /** a file or folder of the mod, as its place names it */
    static final class Item {
        final String id, name;
        final boolean dir;

        Item(String id, String name, boolean dir) {
            this.id = id;
            this.name = name;
            this.dir = dir;
        }
    }

    /** where the mod is */
    interface Place {
        List<Item> list(Item folder) throws IOException;

        void copy(Item file, File to) throws IOException;
    }

    private final Place from;

    private Mod(Place from) {
        this.from = from;
    }

    /** the chosen folder, a car or a parent of some, into dir; the folder of the copy (without a car it is empty, and app.py says so) */
    static File copy(Place from, Item chosen, File dir) throws IOException {
        File here = folder(inside(dir, chosen.name));
        Mod m = new Mod(from);
        List<Item> in = m.list(chosen);
        // (the person chose this very folder, so a model is enough)
        if (!m.cars(in, here, 0) && model(in)) m.car(in, here);
        return here;
    }

    /** (the name comes from another app: only its last part counts) */
    static File inside(File dir, String name) throws IOException {
        String last = new File(name).getName();
        if (last.isEmpty() || last.equals("..") || last.equals(".")) throw new IOException("an odd name: " + name);
        return new File(folder(dir), last);
    }

    private static File folder(File f) throws IOException {
        if (!f.isDirectory() && !f.mkdirs()) throw new IOException("no room for " + f);
        return f;
    }

    /** app.py's cars_in(): whether there was one */
    private boolean cars(List<Item> in, File here, int deep) throws IOException {
        if (model(in) && marked(in)) {
            car(in, here);
            return true;
        }
        boolean found = false;
        if (deep < DEEP)
            for (Item d : in)
                if (d.dir) found |= cars(list(d), new File(here, d.name), deep + 1);
        return found;
    }

    private static boolean model(List<Item> in) {
        for (Item f : in) if (!f.dir && ends(f, ".kn5") && !low(f).contains("collider")) return true;
        return false;
    }

    /** app.py's CAR_MARKS */
    private boolean marked(List<Item> in) throws IOException {
        return at(in, "data.acd") != null || at(in, "collider.kn5") != null || at(list(at(in, "ui")), "ui_car.json") != null || at(list(at(in, "data")), "car.ini") != null;
    }

    private void car(List<Item> in, File here) throws IOException {
        folder(here);
        // (each model's and bank's name may be the key of data.acd; the pictures stand for a skin where there is none)
        for (Item f : in) if (ends(f, ".kn5") || ends(f, ".bank")) file(f, here);
        files(in, here, "data.acd", "logo.png", "livery.png", "preview.jpg", "preview.png");
        part(in, here, "ui", "ui_car.json", "badge.png");
        part(in, here, "data", "car.ini", "engine.ini", "drivetrain.ini", "analog_instruments.ini");
        part(in, here, "animations", "uma_idle.ksanim", "uma_walk.ksanim", "uma_jog.ksanim", "uma_run.ksanim");

        Item sfx = at(in, "sfx");
        for (Item f : list(sfx)) if (ends(f, ".bank") || ends(f, ".kn5")) file(f, new File(here, sfx.name));
        part(in, here, "sfx", "GUIDs.txt");

        Item more = at(in, "extension");
        part(in, here, "extension", "pasos.wav");
        Item audio = at(list(more), "audio");
        for (Item f : list(audio))
            if ((low(f).startsWith("hoof_soft_") || low(f).startsWith("hoof_hard_")) && ends(f, ".wav")) file(f, new File(new File(here, more.name), audio.name));

        // each skin whole: the model says what its pictures are called. An empty one counts too, as it does for Textures.skins
        Item skins = at(in, "skins");
        int n = 0;
        for (Item s : list(skins)) if (s.dir && n++ < PAINTS) all(s, new File(new File(here, skins.name), s.name));
    }

    /** these files of a folder in the car */
    private void part(List<Item> in, File here, String name, String... wanted) throws IOException {
        Item d = at(in, name);
        if (d != null) files(list(d), new File(here, d.name), wanted);
    }

    private void files(List<Item> in, File here, String... wanted) throws IOException {
        for (String w : wanted) file(at(in, w), here);
    }

    private void file(Item f, File here) throws IOException {
        if (f != null && !f.dir) from.copy(f, inside(here, f.name));
    }

    private void all(Item d, File here) throws IOException {
        folder(here);
        for (Item f : list(d)) {
            if (f.dir) all(f, new File(here, f.name));
            else file(f, here);
        }
    }

    /** acdata.py's inside(): sorted as Python does it; nothing if there is no such folder */
    private List<Item> list(Item d) throws IOException {
        List<Item> out = new ArrayList<>();
        if (d == null || !d.dir) return out;
        for (Item f : from.list(d)) {
            String last = new File(f.name).getName();
            if (last.isEmpty() || last.equals("..") || last.equals(".")) throw new IOException("an odd name: " + f.name);
            out.add(new Item(f.id, last, f.dir));
        }
        out.sort((a, b) -> order(a.name, b.name));
        return out;
    }

    /** acdata.py's at(): the name itself, else the first that differs only in upper and lower case */
    private static Item at(List<Item> in, String name) {
        for (Item f : in) if (f.name.equals(name)) return f;
        for (Item f : in) if (low(f).equals(name.toLowerCase(Locale.ROOT))) return f;
        return null;
    }

    private static String low(Item f) {
        return f.name.toLowerCase(Locale.ROOT); // (in Turkish the small I is another letter)
    }

    private static boolean ends(Item f, String end) {
        return low(f).endsWith(end);
    }

    /** by code points, as Python; String.compareTo puts an emoji before some letters */
    private static int order(String a, String b) {
        int i = 0;
        while (i < a.length() && i < b.length()) {
            int x = a.codePointAt(i), y = b.codePointAt(i);
            if (x != y) return Integer.compare(x, y);
            i += Character.charCount(x);
        }
        return Integer.compare(a.length(), b.length());
    }
}
