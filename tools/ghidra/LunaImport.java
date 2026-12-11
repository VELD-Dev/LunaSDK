// Apply decls/ names to Ghidra: the plan written by
// tools/symbols/lunasync.py plan (docs/ghidra-sync.md).
//
// Every function gets its decls name ("Class::Name" puts it in namespace
// Class), its doc, evidence and status as plate comment, and the tag LUNA.
// Every global gets a primary label with its name, the same comment and a
// bookmark of category LUNA. So LunaExport.java exports them back unchanged.
//
// Usage: LunaImport.java <plan.json>   (asks for the file if no argument)
//@category LunaSDK

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import ghidra.app.script.GhidraScript;
import ghidra.app.util.NamespaceUtils;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.BookmarkType;
import ghidra.program.model.listing.CodeUnit;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.Namespace;
import ghidra.program.model.symbol.SourceType;

import java.io.File;
import java.io.FileReader;
import java.io.Reader;

public class LunaImport extends GhidraScript {
    static final String MARK = "LUNA";

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        File in = args.length > 0 ? new File(args[0]) : askFile("LunaSDK import plan", "Import");
        JsonObject plan;
        try (Reader r = new FileReader(in)) {
            plan = JsonParser.parseReader(r).getAsJsonObject();
        }
        int nf = 0, ng = 0;
        for (JsonElement e : plan.getAsJsonArray("functions")) {
            JsonObject o = e.getAsJsonObject();
            Address a = toAddr(o.get("code").getAsLong());
            String full = o.get("name").getAsString();
            Function f = getFunctionAt(a);
            if (f == null) {
                f = createFunction(a, null);
            }
            if (f == null) {
                println("cannot create a function at " + a + " for " + full);
                continue;
            }
            int sep = full.lastIndexOf("::");
            Namespace ns = sep < 0 ? currentProgram.getGlobalNamespace()
                : NamespaceUtils.createNamespaceHierarchy(full.substring(0, sep), null, currentProgram,
                    SourceType.USER_DEFINED);
            f.setParentNamespace(ns);
            f.setName(full.substring(sep < 0 ? 0 : sep + 2), SourceType.USER_DEFINED);
            currentProgram.getListing().setComment(a, CodeUnit.PLATE_COMMENT, o.get("comment").getAsString());
            f.addTag(MARK);
            nf++;
        }
        for (JsonElement e : plan.getAsJsonArray("globals")) {
            JsonObject o = e.getAsJsonObject();
            Address a = toAddr(o.get("address").getAsLong());
            createLabel(a, o.get("name").getAsString(), true, SourceType.USER_DEFINED);
            currentProgram.getListing().setComment(a, CodeUnit.PLATE_COMMENT, o.get("comment").getAsString());
            currentProgram.getBookmarkManager().setBookmark(a, BookmarkType.NOTE, MARK, "LunaSDK global");
            ng++;
        }
        println("LunaImport: " + nf + " function(s), " + ng + " global(s)");
    }
}
