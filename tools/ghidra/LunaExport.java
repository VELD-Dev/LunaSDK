// Export the functions and globals marked for LunaSDK to JSON, for
// tools/symbols/lunasync.py merge (docs/ghidra-sync.md).
//
// Marked means: a function with the tag LUNA, or data with a bookmark of
// category LUNA. For each function: name, namespace, code address, its .opd
// descriptor (found by searching data for the 8 bytes {code, toc}, with toc
// the r2 value Ghidra assigns at the entry), the first instruction word, the
// prototype as Ghidra types, and the plate comment. For each global: name,
// namespace, address, data type and plate comment.
//
// Usage: LunaExport.java <output.json>   (asks for the file if no argument)
//@category LunaSDK

import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.lang.Register;
import ghidra.program.model.listing.Bookmark;
import ghidra.program.model.listing.CodeUnit;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionTag;
import ghidra.program.model.listing.Parameter;
import ghidra.program.model.mem.Memory;
import ghidra.program.model.mem.MemoryBlock;
import ghidra.program.model.symbol.Namespace;
import ghidra.program.model.symbol.Symbol;

import java.io.File;
import java.io.FileWriter;
import java.io.Writer;
import java.math.BigInteger;
import java.util.Iterator;

public class LunaExport extends GhidraScript {
    static final String MARK = "LUNA";

    String namespaceOf(Namespace ns) {
        return ns == null || ns.isGlobal() ? "" : ns.getName(true);
    }

    String plate(Address a) {
        String c = currentProgram.getListing().getComment(CodeUnit.PLATE_COMMENT, a);
        return c == null ? "" : c;
    }

    /** Address of the 8-byte-aligned .opd descriptor {code, toc}, or null. */
    Address findOpd(long code, long toc) throws Exception {
        byte[] want = new byte[8];
        for (int i = 0; i < 4; i++) {
            want[i] = (byte) (code >>> (24 - 8 * i));
            want[4 + i] = (byte) (toc >>> (24 - 8 * i));
        }
        Memory mem = currentProgram.getMemory();
        for (MemoryBlock b : mem.getBlocks()) {
            if (!b.isInitialized() || b.isExecute() || b.isOverlay()) {
                continue;
            }
            Address at = b.getStart();
            while (at != null && at.compareTo(b.getEnd()) <= 0) {
                Address hit = mem.findBytes(at, b.getEnd(), want, null, true, monitor);
                if (hit == null) {
                    break;
                }
                if (hit.getOffset() % 8 == 0) {
                    return hit;
                }
                at = hit.add(1);
            }
        }
        return null;
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        File out = args.length > 0 ? new File(args[0]) : askFile("LunaSDK export", "Export");
        Memory mem = currentProgram.getMemory();
        Register r2 = currentProgram.getRegister("r2");

        JsonObject root = new JsonObject();
        root.addProperty("program", currentProgram.getName());
        JsonArray functions = new JsonArray();
        for (Function f : currentProgram.getFunctionManager().getFunctions(true)) {
            boolean marked = false;
            for (FunctionTag t : f.getTags()) {
                marked |= t.getName().equals(MARK);
            }
            if (!marked) {
                continue;
            }
            Address entry = f.getEntryPoint();
            JsonObject o = new JsonObject();
            o.addProperty("name", f.getName());
            o.addProperty("namespace", namespaceOf(f.getParentNamespace()));
            o.addProperty("code", entry.getOffset());
            o.addProperty("first_insn", mem.getInt(entry) & 0xFFFFFFFFL);
            BigInteger toc = r2 == null ? null
                : currentProgram.getProgramContext().getValue(r2, entry, false);
            if (toc != null) {
                Address opd = findOpd(entry.getOffset(), toc.longValue());
                if (opd != null) {
                    o.addProperty("opd", opd.getOffset());
                    o.addProperty("toc", toc.longValue() & 0xFFFFFFFFL);
                }
            }
            if (!o.has("opd")) {
                println("no .opd descriptor for " + f.getName(true) + " at " + entry);
            }
            o.addProperty("return", f.getReturnType().getDisplayName());
            JsonArray params = new JsonArray();
            for (Parameter p : f.getParameters()) {
                JsonObject po = new JsonObject();
                po.addProperty("name", p.getName());
                po.addProperty("type", p.getDataType().getDisplayName());
                params.add(po);
            }
            o.add("params", params);
            o.addProperty("comment", plate(entry));
            functions.add(o);
        }
        root.add("functions", functions);

        JsonArray globals = new JsonArray();
        Iterator<Bookmark> it = currentProgram.getBookmarkManager().getBookmarksIterator();
        while (it.hasNext()) {
            Bookmark bm = it.next();
            if (!bm.getCategory().equals(MARK)) {
                continue;
            }
            Address a = bm.getAddress();
            Symbol s = currentProgram.getSymbolTable().getPrimarySymbol(a);
            if (s == null) {
                println("LUNA bookmark without a symbol at " + a);
                continue;
            }
            Data d = getDataAt(a);
            JsonObject o = new JsonObject();
            o.addProperty("name", s.getName());
            o.addProperty("namespace", namespaceOf(s.getParentNamespace()));
            o.addProperty("address", a.getOffset());
            o.addProperty("type", d == null ? "" : d.getDataType().getDisplayName());
            o.addProperty("comment", plate(a));
            globals.add(o);
        }
        root.add("globals", globals);

        try (Writer w = new FileWriter(out)) {
            new GsonBuilder().setPrettyPrinting().create().toJson(root, w);
        }
        println("LunaExport: " + functions.size() + " function(s), " + globals.size() + " global(s) -> " + out);
    }
}
