// Ghidra headless post-script: decompile every function of the analysed binary to pseudo-C, one text file.
// Usage (via ios_decompile.sh): analyzeHeadless <proj> <name> -import <bin> -postScript DecompileAll.java <out.c>
// Each function is written with its address and (recovered Obj-C / Swift) name; failures are noted, not fatal.
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
import java.io.PrintWriter;

public class DecompileAll extends GhidraScript {
    @Override
    public void run() throws Exception {
        String out = getScriptArgs().length > 0 ? getScriptArgs()[0] : currentProgram.getName() + ".c";
        DecompInterface d = new DecompInterface();
        d.openProgram(currentProgram);
        int ok = 0, bad = 0;
        // append: a static library is imported as one program per .o, all written to the same file
        try (PrintWriter w = new PrintWriter(new java.io.FileWriter(out, true))) {
            w.println("\n// ======== " + currentProgram.getName() + " (Ghidra " + getGhidraVersion() + ")");
            for (Function f : currentProgram.getFunctionManager().getFunctions(true)) {
                if (monitor.isCancelled()) break;
                if (f.isThunk() || f.isExternal()) continue;
                DecompileResults r = d.decompileFunction(f, 60, monitor);
                w.println("\n// ---- " + f.getEntryPoint() + " " + f.getName(true));
                if (r != null && r.decompileCompleted()) { w.println(r.getDecompiledFunction().getC()); ok++; }
                else { w.println("// decompile failed: " + (r == null ? "null" : r.getErrorMessage())); bad++; }
            }
        }
        d.dispose();
        println("DecompileAll: " + ok + " functions ok, " + bad + " failed -> " + out);
    }
}
