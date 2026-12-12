// Import Luna::Unsafe call traces (LUNA_UNSAFE_TRACE, sdk/include/luna/unsafe.h)
// into Ghidra: for each traces/<name>.json a mod wrote, the function at its
// code address gets a pre comment with the call count and the registers of
// the recorded calls, and a bookmark of category LunaTrace. Plate comments
// (decls/ docs, docs/ghidra-sync.md) are left alone. Importing again replaces
// the trace comment.
//
// Usage: LunaTraceImport.java <traces folder or .json file>   (asks if no argument)
//@category LunaSDK

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.CodeUnit;
import ghidra.program.model.listing.Function;

import java.io.File;
import java.io.FileReader;
import java.io.Reader;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public class LunaTraceImport extends GhidraScript {
    static final String MARK = "Luna trace";
    static final String[] GPR = {"r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10"};

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        File in = args.length > 0 ? new File(args[0]) : askDirectory("Luna traces folder", "Import");
        List<File> files = new ArrayList<>();
        if (in.isDirectory()) {
            File[] all = in.listFiles((d, n) -> n.endsWith(".json"));
            if (all != null) {
                Arrays.sort(all);
                files.addAll(Arrays.asList(all));
            }
        } else {
            files.add(in);
        }
        int n = 0;
        for (File f : files) {
            JsonObject t;
            try (Reader r = new FileReader(f)) {
                t = JsonParser.parseReader(r).getAsJsonObject();   // lenient: the // comment is fine
            } catch (Exception e) {
                println(f.getName() + ": not a trace (" + e.getMessage() + ")");
                continue;
            }
            if (!t.has("code") || !t.has("calls")) {
                println(f.getName() + ": not a trace");
                continue;
            }
            Address a = toAddr(Long.decode(t.get("code").getAsString()));
            Function fn = getFunctionAt(a);
            if (fn == null) fn = createFunction(a, null);
            String text = describe(t);
            String old = currentProgram.getListing().getComment(CodeUnit.PRE_COMMENT, a);
            currentProgram.getListing().setComment(a, CodeUnit.PRE_COMMENT, replace(old, text));
            createBookmark(a, "LunaTrace", t.get("calls").getAsLong() + " calls");
            println(a + " " + (fn != null ? fn.getName() : "?") + ": " + t.get("calls").getAsLong() + " calls");
            n++;
        }
        println(n + " trace(s) imported");
    }

    // The trace paragraph: from MARK to the end (the importer writes it last).
    static String replace(String old, String text) {
        if (old == null || old.isEmpty()) return text;
        int at = old.indexOf(MARK);
        String keep = at < 0 ? old : old.substring(0, at);
        keep = keep.replaceAll("\\s+$", "");
        return keep.isEmpty() ? text : keep + "\n\n" + text;
    }

    static String describe(JsonObject t) {
        StringBuilder s = new StringBuilder();
        s.append(MARK).append(" (").append(str(t, "title_id")).append(", EBOOT ")
            .append(str(t, "eboot_sha1")).append("): ").append(t.get("calls").getAsLong()).append(" calls.");
        sample(s, "first", t.getAsJsonArray("first"));
        sample(s, "last", t.getAsJsonArray("last"));
        return s.toString();
    }

    static void sample(StringBuilder s, String label, JsonArray a) {
        if (a == null || a.size() == 0) return;
        s.append("\n").append(label).append(":");
        for (JsonElement e : a) {
            JsonObject o = e.getAsJsonObject();
            s.append("\n  ");
            for (String r : GPR) s.append(r).append('=').append(str(o, r)).append(' ');
            s.append("f1=").append(str(o, "f1")).append(" -> ").append(str(o, "ret"))
                .append(" / ").append(str(o, "fret"));
        }
    }

    static String str(JsonObject o, String k) {
        return o.has(k) && !o.get(k).isJsonNull() ? o.get(k).getAsString() : "?";
    }
}
