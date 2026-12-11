// Apply decls/ names to Ghidra: the plan written by
// tools/symbols/lunasync.py plan (docs/ghidra-sync.md).
//
// Every function gets its decls name ("Class::Name" puts it in namespace
// Class), its doc, evidence and status as plate comment, and the tag LUNA.
// Every global gets a primary label with its name, the same comment and a
// bookmark of category LUNA. So LunaExport.java exports them back unchanged.
//
// For every class of the plan ("classes": the .fields classes of the class
// table): the label Class::vtable with a plate comment, and, when its vtable
// slot 6 (Update) differs from its parent's, the function there is named
// Class::Update. Only functions that still have Ghidra's default name are
// renamed; these get no LUNA tag (they are not declared in decls/).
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
import ghidra.program.model.symbol.SymbolTable;

import java.io.File;
import java.io.FileReader;
import java.io.Reader;
import java.util.HashMap;
import java.util.Map;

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
        int nv = 0, nu = 0;
        if (plan.has("classes")) {
            SymbolTable st = currentProgram.getSymbolTable();
            Map<Long, String> updateOwner = new HashMap<>();
            for (JsonElement e : plan.getAsJsonArray("classes")) {
                JsonObject o = e.getAsJsonObject();
                String name = o.get("name").getAsString();
                long number = o.get("number").getAsLong();
                Address vt = toAddr(o.get("vtable").getAsLong());
                long pvt = o.get("parent_vtable").getAsLong();
                Namespace ns = NamespaceUtils.createNamespaceHierarchy(name, null, currentProgram,
                    SourceType.USER_DEFINED);
                st.createLabel(vt, "vtable", ns, SourceType.USER_DEFINED);
                String parent = o.get("parent").getAsLong() < 0 ? "none"
                    : String.format("0x%X %s", o.get("parent").getAsLong(), o.get("parent_name").getAsString());
                currentProgram.getListing().setComment(vt, CodeUnit.PLATE_COMMENT, String.format(
                    "Vtable of class 0x%X %s (size 0x%X, parent %s), from the class table "
                    + "(symbols/<game>/<version>-classes.csv). Entries are .opd descriptor addresses; "
                    + "slot 6 (+0x18) is Update.", number, name, o.get("size").getAsLong(), parent));
                nv++;
                long slot = getInt(vt.add(0x18)) & 0xFFFFFFFFL;
                long parentSlot = pvt == 0 ? 0 : getInt(toAddr(pvt + 0x18)) & 0xFFFFFFFFL;
                if (slot == 0 || slot == parentSlot) {
                    continue;
                }
                Address code = toAddr(getInt(toAddr(slot)) & 0xFFFFFFFFL);
                if (updateOwner.containsKey(code.getOffset())) {
                    println("Update " + code + " also introduced by " + name + " (named after "
                        + updateOwner.get(code.getOffset()) + ")");
                    continue;
                }
                Function f = getFunctionAt(code);
                if (f == null) {
                    f = createFunction(code, null);
                }
                if (f == null || f.getSymbol().getSource() != SourceType.DEFAULT
                        && !f.getName().startsWith(".opd.FUN_")) {
                    continue;
                }
                f.setParentNamespace(ns);
                f.setName("Update", SourceType.USER_DEFINED);
                currentProgram.getListing().setComment(code, CodeUnit.PLATE_COMMENT, String.format(
                    "Update of class 0x%X %s: slot 6 of %s::vtable (.opd %s), not inherited from "
                    + "its parent. Named from the class table, not declared in decls/.",
                    number, name, name, toAddr(slot)));
                updateOwner.put(code.getOffset(), name);
                nu++;
            }
        }
        println("LunaImport: " + nf + " function(s), " + ng + " global(s), " + nv + " vtable(s), "
            + nu + " Update function(s) named");
    }
}
