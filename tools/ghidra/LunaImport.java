// Apply decls/ names to Ghidra: the plan written by
// tools/symbols/lunasync.py plan (docs/ghidra-sync.md).
//
// Every function gets its decls name ("Class::Name" puts it in namespace
// Class), its doc, evidence and status as plate comment, and the tag LUNA.
// Every global gets a primary label with its name, the same comment and a
// bookmark of category LUNA. So LunaExport.java exports them back unchanged.
//
// For every class of the plan ("classes": .fields classes and skeletons of the
// class table): the label Class::vtable with a plate comment. For every vtable
// slot function ("slots", declared in decls/ with `slot`): a plate comment
// giving its slot and classes, and, when decls/ names that slot (types.yaml
// vtables `names`, e.g. slot 6 Update below MobyBaseUpdate), the name
// Class::Name. Only functions that still have Ghidra's default name are
// renamed, and only comments that are empty or written by this script are
// replaced; these get no LUNA tag (they are unknown declarations in decls/).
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

public class LunaImport extends GhidraScript {
    static final String MARK = "LUNA";
    static final String SLOT_PREFIX = "Vtable slot";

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
        int nv = 0, nu = 0, nc = 0;
        if (plan.has("classes")) {
            SymbolTable st = currentProgram.getSymbolTable();
            for (JsonElement e : plan.getAsJsonArray("classes")) {
                JsonObject o = e.getAsJsonObject();
                String name = o.get("name").getAsString();
                long number = o.get("number").getAsLong();
                Address vt = toAddr(o.get("vtable").getAsLong());
                Namespace ns = NamespaceUtils.createNamespaceHierarchy(name, null, currentProgram,
                    SourceType.USER_DEFINED);
                st.createLabel(vt, "vtable", ns, SourceType.USER_DEFINED);
                String parent = o.get("parent").getAsLong() < 0 ? "none"
                    : String.format("0x%X %s", o.get("parent").getAsLong(), o.get("parent_name").getAsString());
                long slots = o.has("slots") ? o.get("slots").getAsLong() : 0;
                currentProgram.getListing().setComment(vt, CodeUnit.PLATE_COMMENT, String.format(
                    "Vtable of class 0x%X %s (size 0x%X, parent %s), from the class table "
                    + "(symbols/<game>/<version>-classes.csv). Entries are .opd descriptor addresses%s. "
                    + "Below MobyBaseUpdate (0x47), slot 6 (+0x18) is Update.", number, name,
                    o.get("size").getAsLong(), parent,
                    slots > 0 ? String.format("; %d slots (decls/<game>/types.yaml)", slots) : ""));
                nv++;
            }
        }
        if (plan.has("slots")) {
            for (JsonElement e : plan.getAsJsonArray("slots")) {
                JsonObject o = e.getAsJsonObject();
                Address code = toAddr(o.get("code").getAsLong());
                long slot = o.get("slot").getAsLong();
                StringBuilder classes = new StringBuilder();
                String first = null;
                for (JsonElement c : o.getAsJsonArray("classes")) {
                    classes.append(classes.length() > 0 ? ", " : "").append(c.getAsString());
                    first = first == null ? c.getAsString() : first;
                }
                Function f = getFunctionAt(code);
                if (f == null) {
                    f = createFunction(code, null);
                }
                if (f == null) {
                    println("cannot create a function at " + code + " (" + o.get("decl").getAsString() + ")");
                    continue;
                }
                String name = o.get("name").getAsString();
                String old = currentProgram.getListing().getComment(CodeUnit.PLATE_COMMENT, code);
                if (old == null || old.startsWith(SLOT_PREFIX) || old.startsWith("Update of class ")) {
                    currentProgram.getListing().setComment(code, CodeUnit.PLATE_COMMENT, String.format(
                        SLOT_PREFIX + " %d (+0x%X)%s of %s, not inherited from the parent. Declared in decls/ as %s "
                        + "(status %s).", slot, 4 * slot, name.isEmpty() ? "" : ", " + name, classes,
                        o.get("decl").getAsString(), o.get("status").getAsString()));
                    nc++;
                }
                boolean isDefault = f.getSymbol().getSource() == SourceType.DEFAULT
                    || f.getName().startsWith(".opd.FUN_");
                if (!name.isEmpty() && isDefault) {
                    f.setParentNamespace(NamespaceUtils.createNamespaceHierarchy(first, null, currentProgram,
                        SourceType.USER_DEFINED));
                    f.setName(name, SourceType.USER_DEFINED);
                    nu++;
                }
            }
        }
        println("LunaImport: " + nf + " function(s), " + ng + " global(s), " + nv + " vtable(s), "
            + nc + " slot comment(s), " + nu + " slot function(s) named");
    }
}
