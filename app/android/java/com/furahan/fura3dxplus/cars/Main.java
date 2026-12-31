package com.furahan.fura3dxplus.cars;

import android.app.AlertDialog;
import android.app.DownloadManager;
import android.app.NativeActivity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentUris;
import android.content.ContentValues;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Process;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import android.provider.MediaStore.Downloads;
import android.text.InputFilter;
import android.text.InputType;
import android.util.Log;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.EditText;
import android.window.OnBackInvokedDispatcher;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;

/** The car converter on Android. The window is the Rust program's (src/, the same as on a PC); this class does what only Java can: choosers, keyboard, Downloads. */
public class Main extends NativeActivity {
    static { System.loadLibrary("carconv"); }

    private static Main me;
    private static int picks;
    private String into;

    /** to the window: phone::told() there */
    static native void tell(String what, String text);

    @Override
    protected void onCreate(Bundle saved) {
        me = this;
        tell("FURA_FILES", getFilesDir().getPath());
        tell("FURA_CACHE", getCacheDir().getPath());
        tell("FURA_LIBS", getApplicationInfo().nativeLibraryDir);
        super.onCreate(null);
        getWindow().getDecorView().setOnApplyWindowInsetsListener((v, i) -> {
            tell("room", i.getSystemWindowInsetTop() + " " + i.getSystemWindowInsetBottom());
            return i;
        });
        // shortcut: before Android 13 the back button does nothing here, as the window's library keeps the key to itself; Home works
        if (Build.VERSION.SDK_INT >= 33)
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, () -> tell("back", ""));
    }

    /** the window's library can begin only once in a process, and a converter that still runs has to end with it */
    @Override
    protected void onDestroy() {
        super.onDestroy();
        Process.killProcess(Process.myPid());
    }

    /** from the window: phone::call() there, from a thread that is not Java's own */
    static String call(String what, String a, String b) {
        try {
            switch (what) {
                case "there": return me.find(a) == null ? "" : "yes";
                case "save": return me.save(new File(a));
                case "broken": Log.e("carconv", a); break;
                default:
            }
            me.runOnUiThread(() -> me.show(what, a, b));
            return "";
        } catch (Exception e) {
            Log.e("carconv", what, e);
            return why(e);
        }
    }

    private static String why(Exception e) {
        return e.getMessage() == null ? e.toString() : e.getMessage();
    }

    private void show(String what, String a, String b) {
        try {
            if (what.equals("pick")) {
                into = b;
                Intent i = new Intent(a.equals("folder") ? Intent.ACTION_OPEN_DOCUMENT_TREE : Intent.ACTION_OPEN_DOCUMENT);
                i.putExtra(DocumentsContract.EXTRA_INITIAL_URI, DocumentsContract.buildDocumentUri("com.android.externalstorage.documents", "primary:Download"));
                if (!a.equals("folder"))
                    i.addCategory(Intent.CATEGORY_OPENABLE).setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                startActivityForResult(i, a.equals("folder") ? 2 : 1);
            } else if (what.equals("ask")) {
                ask(a.split("\n", 3), b);
            } else if (what.equals("copy")) {
                // (Android hands over at most 1 MB between programs)
                getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("log", a.substring(Math.max(0, a.length() - 200000))));
            } else if (what.equals("downloads")) {
                startActivity(new Intent(DownloadManager.ACTION_VIEW_DOWNLOADS));
            } else if (what.equals("leave")) {
                moveTaskToBack(true);
            } else if (what.equals("busy")) {
                if (a.isEmpty()) getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                else getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            } else if (what.equals("broken")) {
                new AlertDialog.Builder(this).setTitle("The car converter stopped working").setMessage(a).setCancelable(false).setPositiveButton("Close", (d, w) -> finishAndRemoveTask()).show();
            }
        } catch (Exception e) {
            Log.e("carconv", what, e);
            if (what.equals("pick")) {
                tell("not picked", why(e));
                tell("picking is over", "");
            }
        }
    }

    /** a field's text; how = its name, the most letters, what to say about it */
    private void ask(String[] how, String now) {
        EditText e = new EditText(this);
        e.setSingleLine(true);
        e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        e.setFilters(new InputFilter[] {new InputFilter.LengthFilter(Integer.parseInt(how[1]))});
        e.setHint(how[2]);
        e.setText(now);
        e.setSelection(e.length());
        AlertDialog d = new AlertDialog.Builder(this).setTitle(how[0]).setView(e).setPositiveButton("OK", (x, w) -> tell("typed " + how[0], e.getText().toString())).setNegativeButton("Cancel", null).create();
        d.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE);
        d.show();
        e.requestFocus();
    }

    @Override
    protected void onActivityResult(int code, int result, Intent got) {
        ArrayList<Uri> all = new ArrayList<>();
        if (result == RESULT_OK && got != null) {
            if (got.getClipData() != null)
                for (int i = 0; i < got.getClipData().getItemCount(); i++) all.add(got.getClipData().getItemAt(i).getUri());
            else if (got.getData() != null) all.add(got.getData());
        }
        File to = into == null ? new File(getCacheDir(), "work-0") : new File(into);
        new Thread(() -> {
            for (Uri u : all) {
                File d = new File(to, "" + ++picks);
                try {
                    tell("picked", (code == 2 ? copyTree(u, DocumentsContract.getTreeDocumentId(u), d) : copy(u, d, name(u))).getPath());
                } catch (Exception e) {
                    Log.e("carconv", "copy", e);
                    wipe(d);
                    tell("not picked", "It could not be copied: " + why(e));
                }
            }
            tell("picking is over", "");
        }).start();
    }

    private static void wipe(File f) {
        File[] in = f.listFiles();
        if (in != null) for (File x : in) wipe(x);
        f.delete();
    }

    private String name(Uri u) {
        try (Cursor c = getContentResolver().query(u, new String[] {Document.COLUMN_DISPLAY_NAME}, null, null, null)) {
            return c != null && c.moveToFirst() && c.getString(0) != null ? c.getString(0) : "mod.zip";
        }
    }

    /** (the name comes from another app: only its last part counts) */
    private static File inside(File dir, String name) throws IOException {
        String last = new File(name).getName();
        if (last.isEmpty() || last.equals("..") || last.equals(".")) throw new IOException("an odd name: " + name);
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("no room for " + dir);
        return new File(dir, last);
    }

    private File copy(Uri u, File dir, String name) throws IOException {
        File f = inside(dir, name);
        try (InputStream in = getContentResolver().openInputStream(u); OutputStream out = new FileOutputStream(f)) {
            if (in == null) throw new IOException("it cannot be opened");
            pump(in, out);
        }
        return f;
    }

    private static void pump(InputStream in, OutputStream out) throws IOException {
        byte[] b = new byte[1 << 18];
        for (int n; (n = in.read(b)) > 0; ) out.write(b, 0, n);
    }

    /** a folder with all that is in it; the folder of the copy */
    private File copyTree(Uri tree, String id, File dir) throws IOException {
        File here = inside(dir, name(DocumentsContract.buildDocumentUriUsingTree(tree, id)));
        if (!here.mkdirs()) throw new IOException("no room for " + here);
        try (Cursor c = getContentResolver().query(DocumentsContract.buildChildDocumentsUriUsingTree(tree, id), new String[] {Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE}, null, null, null)) {
            while (c != null && c.moveToNext()) {
                if (Document.MIME_TYPE_DIR.equals(c.getString(2))) copyTree(tree, c.getString(0), here);
                else copy(DocumentsContract.buildDocumentUriUsingTree(tree, c.getString(0)), here, c.getString(1));
            }
        }
        return here;
    }

    /** this app's own file of that name in Downloads (it sees no others) */
    private Uri find(String name) {
        try (Cursor c = getContentResolver().query(Downloads.EXTERNAL_CONTENT_URI, new String[] {Downloads._ID}, Downloads.DISPLAY_NAME + "=? AND " + Downloads.IS_PENDING + "=0", new String[] {name}, null)) {
            return c != null && c.moveToFirst() ? ContentUris.withAppendedId(Downloads.EXTERNAL_CONTENT_URI, c.getLong(0)) : null;
        }
    }

    /** a finished pack into Downloads; one that is there is replaced once the new one is whole. "" or what went wrong */
    private String save(File f) throws IOException {
        Uri old = find(f.getName());
        ContentValues v = new ContentValues();
        v.put(Downloads.DISPLAY_NAME, f.getName());
        v.put(Downloads.MIME_TYPE, "application/octet-stream");
        v.put(Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
        v.put(Downloads.IS_PENDING, 1);
        Uri u = getContentResolver().insert(Downloads.EXTERNAL_CONTENT_URI, v);
        if (u == null) return "Android gave no place in Downloads.";
        try (InputStream in = new FileInputStream(f); OutputStream out = getContentResolver().openOutputStream(u)) {
            pump(in, out);
        } catch (IOException e) {
            getContentResolver().delete(u, null, null);
            throw e;
        }
        if (old != null) getContentResolver().delete(old, null, null);
        v.clear();
        v.put(Downloads.IS_PENDING, 0);
        v.put(Downloads.DISPLAY_NAME, f.getName());
        getContentResolver().update(u, v, null, null);
        return "";
    }
}
