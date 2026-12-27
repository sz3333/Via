package org.lidf1x.via.crh;

import android.app.Activity;
import android.app.ProgressDialog;
import android.content.Context;
import android.content.res.Resources;
import android.content.res.loader.ResourcesLoader;
import android.content.res.loader.ResourcesProvider;
import android.os.Build;
import android.os.ParcelFileDescriptor;
import android.widget.Toast;
import java.io.*;
import java.net.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.zip.GZIPInputStream;

public final class Packs {
    public interface Callback { void apply(int index); }
    private static final HashMap<String,String> hashes = new HashMap<>();
    private static final Set<String> installed = new HashSet<>();
    private static File directory;
    private static String root;

    public static void init(Context app) {
        directory = new File(app.getNoBackupFilesDir(), "language-770");
        directory.mkdirs();
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                app.getAssets().open("crh-packs.txt"), "UTF-8"))) {
            root = reader.readLine();
            String line;
            while ((line = reader.readLine()) != null) {
                String[] kv = line.split(" ");
                hashes.put(kv[0], kv[1]);
                File local = file(kv[0]);
                if (!local.isFile()) continue;
                try (InputStream in = new FileInputStream(local)) {
                    if (verify(in, null, kv[1])) installed.add(kv[0]);
                } catch (IOException ignored) {}
            }
        } catch (IOException ignored) {}
    }

    private static File file(String tag) {
        return new File(directory, tag + "-" + hashes.get(tag) + ".pack");
    }

    private static boolean verify(InputStream in, OutputStream out, String expected) throws IOException {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] buffer = new byte[8192];
            int count, size = 0;
            while ((count = in.read(buffer)) != -1) {
                size += count;
                if (size > 512 * 1024) throw new IOException("Pack too large");
                digest.update(buffer, 0, count);
                if (out != null) out.write(buffer, 0, count);
            }
            StringBuilder actual = new StringBuilder();
            for (byte b : digest.digest()) actual.append(Integer.toHexString(256 + (b & 255)).substring(1));
            return expected.equals(actual.toString());
        } catch (java.security.NoSuchAlgorithmException e) {
            throw new IOException(e);
        }
    }

    private static void download(String tag) throws IOException {
        if (!hashes.containsKey(tag)) throw new IOException("Unknown locale");
        File part = File.createTempFile("lang", ".tmp", directory);
        HttpURLConnection http = (HttpURLConnection)new URL(root + tag + ".pack").openConnection();
        try {
            http.setConnectTimeout(12000);
            http.setReadTimeout(20000);
            http.setInstanceFollowRedirects(false);
            http.setRequestProperty("Accept-Encoding", "identity");
            if (http.getResponseCode() != 200) throw new IOException("HTTP " + http.getResponseCode());
            try (InputStream in = new GZIPInputStream(http.getInputStream());
                 FileOutputStream out = new FileOutputStream(part)) {
                if (!verify(in, out, hashes.get(tag))) throw new IOException("Wrong language checksum");
                out.getFD().sync();
            }
            if (!part.setReadOnly() || !part.renameTo(file(tag))) throw new IOException("Cannot store language");
        } finally {
            http.disconnect();
            part.delete();
        }
    }

    // Keep Android 11 classes out of code loaded on older releases.
    private static final class Modern {
        static final Map<String,ResourcesLoader> cache = new HashMap<>();
        static void load(Resources res, String tag) throws IOException {
            ResourcesLoader loader = cache.get(tag);
            if (loader == null) {
                loader = new ResourcesLoader();
                try (ParcelFileDescriptor fd = ParcelFileDescriptor.open(file(tag), ParcelFileDescriptor.MODE_READ_ONLY)) {
                    loader.addProvider(ResourcesProvider.loadFromApk(fd));
                }
                cache.put(tag, loader);
            }
            res.addLoaders(loader);
        }
    }

    private static boolean load(Context context, String tag) {
        try {
            Resources res = context.getResources();
            if (Build.VERSION.SDK_INT >= 30) {
                Modern.load(res, tag);
            } else {
                Object assets = res.getAssets();
                int cookie = (Integer)assets.getClass().getMethod("addAssetPath", String.class)
                    .invoke(assets, file(tag).getAbsolutePath());
                if (cookie == 0) return false;
                res.updateConfiguration(res.getConfiguration(), res.getDisplayMetrics());
            }
            return true;
        } catch (Exception | LinkageError e) {
            android.util.Log.w("ViaCRH", "Language pack unavailable: " + tag, e);
            return false;
        }
    }

    public static void attach(Context context, String tag) {
        if (!installed.contains(tag)) return;
        if (!load(context, tag)) installed.remove(tag);
        else load(context.getApplicationContext(), tag);
    }

    public static String active(String tag) {
        return "crh-Cyrl".equals(tag) || installed.contains(tag) ? tag : "crh-Latn";
    }

    public static void order(String[] tags) {
        List<String> names = Arrays.asList(tags);
        Collections.swap(names, 0, names.indexOf("crh-Latn"));
        Collections.swap(names, 1, names.indexOf("crh-Cyrl"));
        Arrays.sort(tags, 2, tags.length);
    }

    public static void label(Map<String,String> map) {
        map.remove("");
        map.keySet().retainAll(hashes.keySet());
        for (Map.Entry<String,String> e : map.entrySet()) {
            if (!installed.contains(e.getKey())) e.setValue("↓  " + e.getValue());
        }
        map.put("crh-Latn", "Qırımtatarca (Latin)");
        map.put("crh-Cyrl", "Къырымтатарджа (Кирилл)");
    }

    public static void choose(Context context, String tag, int index, Callback callback) {
        if (tag.equals("crh-Latn") || tag.equals("crh-Cyrl") || installed.contains(tag)) {
            callback.apply(index);
            return;
        }
        while (!(context instanceof Activity) && context instanceof android.content.ContextWrapper) {
            Context base = ((android.content.ContextWrapper) context).getBaseContext();
            if (base == context) break;
            context = base;
        }
        if (!(context instanceof Activity)) return;
        Activity a = (Activity)context;
        if (a.isFinishing() || a.isDestroyed()) return;
        ProgressDialog progress = new ProgressDialog(a);
        progress.setMessage(a.getString(0x7f11010b));
        progress.setCancelable(false);
        progress.show();
        new Thread(() -> {
            try {
                download(tag);
            } catch (Exception e) {
                android.util.Log.w("ViaCRH", "Download failed: " + tag, e);
                a.runOnUiThread(() -> {
                    if (a.isFinishing() || a.isDestroyed()) return;
                    progress.dismiss();
                    Toast.makeText(a, 0x7f110100, Toast.LENGTH_LONG).show();
                });
                return;
            }
            a.runOnUiThread(() -> {
                installed.add(tag);
                if (a.isFinishing() || a.isDestroyed()) return;
                progress.dismiss();
                if (!load(a, tag)) {
                    installed.remove(tag);
                    Toast.makeText(a, 0x7f110100, Toast.LENGTH_LONG).show();
                    return;
                }
                callback.apply(index);
            });
        }, "Via-Language").start();
    }
}
