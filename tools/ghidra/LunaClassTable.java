// Dump a Luna game's class table (parent, size, vtable of every class number)
// by emulating the registration functions Class_RegisterAll calls at boot.
//
// The table is in .bss and filled at run time, so it cannot be read from the
// EBOOT directly. Each registration function is emulated on its own with
// Ghidra's EmulatorHelper; calls are skipped (r3 gets a fake non-null value),
// which is enough because sizes and parents are stored as constants. Vtables
// are read the same way; a value of 0 means it was not a constant.
//
// Usage (Ghidra Script Manager, or headless -postScript):
//   LunaClassTable.java <output.csv>
// Output: number,parent,size,vtable  (parent -1 = no parent)
//
// Addresses below are for A Crack in Time NPUA80966 01.20 (symbols/acit/):
//   Class_RegisterAll 0x3DF404 (static analysis, status named): sets the
//   "registered" flag 0xEE403C, then calls the 23 functions in REGISTER.
//   Class_SizeOf 0x3DF54C reads SIZES, Class_IsA 0x3A8CE0 walks PARENTS,
//   Class_VtableOf 0x3DF4A0 reads VTABLES; all bound-check against COUNT.
// For another game or version, find those functions again and update them.
//@category LunaSDK

import ghidra.app.emulator.EmulatorHelper;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.Listing;

import java.io.FileWriter;
import java.io.PrintWriter;
import java.util.Arrays;

public class LunaClassTable extends GhidraScript {
    static final long[] REGISTER = {
        0x3b286cL, 0x3a888cL, 0x3ac674L, 0x3bb848L, 0x3cc420L, 0x3a8d6cL, 0x3b49e0L, 0x3add78L,
        0x3c2eecL, 0x3aa894L, 0x3cde30L, 0x3c0f28L, 0x3b3130L, 0x3af674L, 0x3d2f60L, 0x3d744cL,
        0x3b7208L, 0x3daa20L, 0x3c8bfcL, 0x3c5834L, 0x3bd9a0L, 0x3cfb68L, 0x3c470cL,
    };
    static final long TOC = 0xd34770L;
    static final long SIZES = 0xedd73cL, PARENTS = 0xedfa3cL, VTABLES = 0xee1d3cL;
    static final int COUNT = 0x8bf;
    static final long STACK = 0x0f000000L, RETURN = 0x07ff0000L;

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        String out = args.length > 0 ? args[0]
                : askFile("Class table CSV", "Save").getAbsolutePath();
        EmulatorHelper emu = new EmulatorHelper(currentProgram);
        try {
            byte[] none = new byte[COUNT * 4];
            Arrays.fill(none, (byte) 0xff);
            emu.writeMemory(toAddr(PARENTS), none);
            emu.writeMemory(toAddr(SIZES), new byte[COUNT * 4]);
            emu.writeMemory(toAddr(VTABLES), new byte[COUNT * 4]);
            Listing listing = currentProgram.getListing();
            for (long f : REGISTER) {
                emu.writeRegister("r1", STACK);
                emu.writeRegister("r2", TOC);
                emu.writeRegister("LR", RETURN);
                emu.writeRegister(emu.getPCRegister(), f);
                int steps = 0, calls = 0;
                String end = "step limit";
                while (steps++ < 2_000_000 && !monitor.isCancelled()) {
                    Address pc = emu.getExecutionAddress();
                    if (pc.getOffset() == RETURN) { end = "returned"; break; }
                    Instruction ins = listing.getInstructionAt(pc);
                    if (ins == null) { end = "no instruction at " + pc; break; }
                    String m = ins.getMnemonicString();
                    if (m.equals("bl") || m.equals("bctrl") || m.equals("bcctrl") || m.equals("blrl")) {
                        emu.writeRegister("r3", 0x0e000000L + calls * 0x10000L);
                        emu.writeRegister(emu.getPCRegister(), pc.getOffset() + 4);
                        calls++;
                        continue;
                    }
                    if (!emu.step(monitor)) { end = "error: " + emu.getLastError(); break; }
                }
                println(String.format("0x%x: %s, %d steps, %d calls skipped", f, end, steps, calls));
            }
            try (PrintWriter w = new PrintWriter(new FileWriter(out))) {
                w.println("number,parent,size,vtable");
                for (int i = 0; i < COUNT; i++) {
                    w.println(String.format("0x%X,%s,%s,%s", i,
                            word(emu, PARENTS + 4L * i), word(emu, SIZES + 4L * i), word(emu, VTABLES + 4L * i)));
                }
            }
            println("written " + out);
        } finally {
            emu.dispose();
        }
    }

    private String word(EmulatorHelper emu, long addr) {
        byte[] b = emu.readMemory(toAddr(addr), 4);
        long v = ((b[0] & 0xffL) << 24) | ((b[1] & 0xffL) << 16) | ((b[2] & 0xffL) << 8) | (b[3] & 0xffL);
        return v == 0xffffffffL ? "-1" : String.format("0x%X", v);
    }
}
