// StoreTest.cs - headless test of the MindStore region of VaMRT_Face.cs (plan 01-13). Run it with: bash vam/test/store_test.sh
//
// The region (between the BEGIN MindStore / END MindStore markers in VaMRT_Face.cs) is compiled together with this file as C# 6 and
// run under Mono. Nothing here touches the disk or VaM: the files are a Dictionary, the clock is a counter, and the codec is a tiny
// 'key=value' test codec (the real JSON codec is plan 01-06's and reaches the store only through MindIO.Parse / MindIO.Format).
// Every value below is invented. Prints each failing check and finally 'store test: N passed, M failed'; returns 1 when M > 0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using System.Text.RegularExpressions;

public static class StoreTest
{
    static int _pass = 0, _fail = 0;

    static void Check(string name, bool ok)
    {
        if (ok) { _pass++; return; }
        _fail++;
        Console.WriteLine("FAIL: " + name);
    }

    static bool Near(float a, float b) { return Math.Abs(a - b) < 0.0001f; }

    static bool NearAll(MindVals a, MindVals b)
    {
        if (a == null || b == null) return false;
        for (int i = 0; i < MindVals.Names.Length; i++) if (!Near(a.V[i], b.V[i])) return false;
        return true;
    }

    // ---------------------------------------------------------------- the in-memory disk and the test codec
    sealed class Rig
    {
        public Dictionary<string, string> Files = new Dictionary<string, string>();
        public List<string> Log = new List<string>();      // the path of every write that completed, in order
        public int ThrowOnWrite = 0;                       // the Nth write from now throws and writes nothing (0 = never)
        public int TearOnWrite = 0;                        // the Nth write from now leaves half its text on disk, then throws (a crash mid-write)
        public int Clock = 0;
        int _n = 0;

        public int Writes { get { return Log.Count; } }

        public void ArmThrow(int n) { _n = 0; ThrowOnWrite = n; TearOnWrite = 0; }
        public void ArmTear(int n) { _n = 0; TearOnWrite = n; ThrowOnWrite = 0; }
        public void Disarm() { ThrowOnWrite = 0; TearOnWrite = 0; }

        public MindIO Io()
        {
            MindIO io = new MindIO();
            io.Exists = delegate(string p) { return Files.ContainsKey(p); };
            io.Read = delegate(string p) { return Files[p]; };
            io.Write = delegate(string p, string text)
            {
                _n++;
                if (ThrowOnWrite != 0 && _n == ThrowOnWrite) throw new Exception("disk full (test)");
                if (TearOnWrite != 0 && _n == TearOnWrite)
                {
                    Files[p] = text.Substring(0, text.Length / 2);
                    throw new Exception("crash mid-write (test)");
                }
                Log.Add(p);
                Files[p] = text;
            };
            io.Parse = Parse;
            io.Format = Format;
            io.Now = delegate() { Clock++; return new DateTime(2026, 11, 23, 10, 0, 0).AddSeconds(Clock); };
            return io;
        }
    }

    static string F4(float f) { return f.ToString("0.0000", CultureInfo.InvariantCulture); }

    static string Row(MindVals v)
    {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < v.V.Length; i++) { if (i > 0) sb.Append(","); sb.Append(F4(v.V[i])); }
        return sb.ToString();
    }

    static MindVals ParseRow(string s)
    {
        string[] p = s.Split(',');
        if (p.Length != MindVals.Names.Length) return null;
        float[] f = new float[p.Length];
        for (int i = 0; i < p.Length; i++)
            if (!float.TryParse(p[i], NumberStyles.Float, CultureInfo.InvariantCulture, out f[i])) return null;
        return new MindVals(f);
    }

    // one 'key=value' per line, a last line 'end=1'; a truncated text has no 'end=1' or a short 'vals=' row and parses to null
    static string Format(MindDoc d)
    {
        StringBuilder sb = new StringBuilder();
        sb.Append("v=" + d.V + "\n");
        sb.Append("c=" + d.C + "\n");
        sb.Append("u=" + d.U + "\n");
        sb.Append("rev=" + d.Rev + "\n");
        sb.Append("hold=" + (d.Hold ? "1" : "0") + "\n");
        sb.Append("saved=" + d.Saved + "\n");
        sb.Append("seedhash=" + d.SeedHash + "\n");
        sb.Append("run=" + d.Run + "\n");
        sb.Append("vals=" + Row(d.Vals) + "\n");
        if (d.Seed != null) sb.Append("seed=" + Row(d.Seed) + "\n");
        if (d.Events != null)
            for (int i = 0; i < d.Events.Count; i++)
                sb.Append("ev=" + d.Events[i].At + "|" + d.Events[i].By + "|" + d.Events[i].Kind + "|" + d.Events[i].Text + "\n");
        sb.Append("end=1\n");
        return sb.ToString();
    }

    static MindDoc Parse(string text)
    {
        if (text == null) return null;
        Dictionary<string, string> kv = new Dictionary<string, string>();
        List<MindEvent> events = new List<MindEvent>();
        foreach (string raw in text.Split('\n'))
        {
            int eq = raw.IndexOf('=');
            if (eq <= 0) continue;
            string k = raw.Substring(0, eq), val = raw.Substring(eq + 1);
            if (k == "ev")
            {
                string[] p = val.Split('|');
                if (p.Length != 4) return null;
                MindEvent e = new MindEvent();
                e.At = p[0]; e.By = p[1]; e.Kind = p[2]; e.Text = p[3];
                events.Add(e);
            }
            else kv[k] = val;
        }
        string[] need = new string[] { "v", "c", "u", "rev", "hold", "vals", "end" };
        for (int i = 0; i < need.Length; i++) if (!kv.ContainsKey(need[i])) return null;
        MindDoc d = new MindDoc();
        int vv, rev;
        if (!int.TryParse(kv["v"], out vv)) return null;
        if (!int.TryParse(kv["rev"], out rev)) return null;
        d.V = vv; d.Rev = rev;
        d.C = kv["c"]; d.U = kv["u"];
        d.Hold = kv["hold"] == "1";
        d.Vals = ParseRow(kv["vals"]);
        if (d.Vals == null) return null;
        d.Seed = kv.ContainsKey("seed") ? ParseRow(kv["seed"]) : null;
        d.SeedHash = kv.ContainsKey("seedhash") ? kv["seedhash"] : "";
        d.Saved = kv.ContainsKey("saved") ? kv["saved"] : "";
        d.Run = kv.ContainsKey("run") ? kv["run"] : "";
        d.Events = events;
        return d;
    }

    // ---------------------------------------------------------------- fixtures
    const string DIR = "Saves/PluginData";

    static MindVals SeedVals() { return new MindVals(new float[] { 0.75f, 0.70f, 0.50f, 0.80f, 0.60f, 0.65f, 0.35f, 0.45f, 0.40f }); }

    static MindDoc MakeDoc(string c, string u, int rev, MindVals vals, bool hold)
    {
        MindDoc d = new MindDoc();
        d.V = 1; d.C = c; d.U = u; d.Rev = rev;
        d.Vals = vals; d.Hold = hold;
        d.Seed = SeedVals();
        d.SeedHash = MindNames.SeedHash(d.Seed);
        d.Events = new List<MindEvent>();
        d.Saved = "2026-11-22T09:00:00";
        return d;
    }

    static string PathOf(string c, string u) { return DIR + "/" + MindNames.FileName(c, u); }

    static MindVals Bump(MindVals v, int i, float by)
    {
        MindVals r = v.Clone();
        r.V[i] += by;
        return r;
    }

    // ---------------------------------------------------------------- Task 1: names
    static void TestNames()
    {
        string fn = MindNames.FileName("Eva", "Alex");
        Check("FileName Eva/Alex matches the pattern", Regex.IsMatch(fn, @"^vamrt_mind_Eva_Alex_[0-9a-f]{8}\.json$"));
        Check("FileName is the same on every call", fn == MindNames.FileName("Eva", "Alex"));

        string bad = MindNames.FileName("..\\CON", "a/b:c");
        Check("hostile name has no backslash", bad.IndexOf('\\') < 0);
        Check("hostile name has no slash", bad.IndexOf('/') < 0);
        Check("hostile name has no colon", bad.IndexOf(':') < 0);
        Check("hostile name has no '..'", bad.IndexOf("..") < 0);
        Check("hostile name keeps the whitelist, the prefix and the suffix",
            Regex.IsMatch(bad, @"^vamrt_mind_[A-Za-z0-9_-]+_[0-9a-f]{8}\.json$"));
        Check("a reserved device name stays behind the prefix", MindNames.FileName("CON", "NUL").StartsWith("vamrt_mind_CON_NUL_"));
        Check("non-ASCII letters are replaced", Regex.IsMatch(MindNames.FileName("Éva", "Tödd"), @"^vamrt_mind_[A-Za-z0-9_-]+_[0-9a-f]{8}\.json$"));

        Check("a 30-character name is cut to 24", MindNames.Sanitize(new string('a', 30)).Length == 24);
        Check("a run of bad characters collapses to one underscore", MindNames.Sanitize("a   b") == "a_b");
        Check("an empty name becomes x", MindNames.Sanitize("") == "x");
        Check("a null name becomes x", MindNames.Sanitize(null) == "x");

        Check("Eva? and Eva_ sanitise alike", MindNames.Sanitize("Eva?") == MindNames.Sanitize("Eva_"));
        Check("Eva? and Eva_ get different file names (the hash)", MindNames.FileName("Eva?", "Alex") != MindNames.FileName("Eva_", "Alex"));
        Check("character and user are not interchangeable", MindNames.FileName("Eva", "Alex") != MindNames.FileName("Alex", "Eva"));

        // FNV-1a 32 test vectors (ASCII: one UTF-16 char is one byte)
        Check("Fnv32 of the empty text is the offset", MindNames.Fnv32("") == 0x811C9DC5u);
        Check("Fnv32 of 'a'", MindNames.Fnv32("a") == 0xE40C292Cu);
        Check("Fnv32 of 'foobar'", MindNames.Fnv32("foobar") == 0xBF9CF968u);

        MindVals s = SeedVals();
        Check("SeedHash is 8 lowercase hex", Regex.IsMatch(MindNames.SeedHash(s), @"^[0-9a-f]{8}$"));
        Check("SeedHash is stable", MindNames.SeedHash(s) == MindNames.SeedHash(SeedVals()));
        Check("SeedHash changes with a value", MindNames.SeedHash(s) != MindNames.SeedHash(Bump(s, 4, 0.01f)));
        Check("SeedText is the canonical text with 2 decimals",
            MindNames.SeedText(s).StartsWith("trust=0.75,affection=0.70,respect=0.50,familiarity=0.80,pride=0.60,"));
    }

    // ---------------------------------------------------------------- Task 1: MindVals
    static void TestVals()
    {
        MindVals a = SeedVals();
        MindVals b = a.Clone();
        b.V[0] = 0.99f;
        Check("Clone is a copy", Near(a.V[0], 0.75f));
        Check("Names has nine entries in protocol order", MindVals.Names.Length == 9 && MindVals.Names[0] == "trust" && MindVals.Names[8] == "forgiveness");

        MindVals c = Bump(Bump(a, 2, 0.004f), 5, 0.2f);
        List<int> ch = MindVals.Changed(a, c, 0.005f);
        Check("Changed ignores a difference up to 0.005 and returns the changed index", ch.Count == 1 && ch[0] == 5);
        Check("Same is true for equal values", MindVals.Same(a, a.Clone(), 0.0005f));
        Check("Same is false past eps", !MindVals.Same(a, Bump(a, 1, 0.01f), 0.0005f));
        Check("Same is true within eps", MindVals.Same(a, Bump(a, 1, 0.0003f), 0.0005f));
    }

    // ---------------------------------------------------------------- Task 1: load
    static void TestLoad()
    {
        string c = "Eva", u = "Alex";
        string path = PathOf(c, u);

        // no main and no .bak: Absent, nothing written, twice
        Rig r = new Rig();
        MindStore s = new MindStore(r.Io());
        Check("a store that was never loaded is NotRequested", s.State == StoreState.NotRequested);
        Check("NotRequested has no current values", s.Current == null);
        Check("Load with no files returns true", s.Load(DIR, c, u, SeedVals()));
        Check("no files: State Absent", s.State == StoreState.Absent);
        Check("no files: zero writes", r.Writes == 0 && r.Files.Count == 0);
        Check("no files: Current is the seed", NearAll(s.Current, SeedVals()));
        Check("no files: Rev is 0", s.Rev == 0);
        Check("the path is the directory plus the file name", s.Path == path);
        s.Load(DIR, c, u, SeedVals());
        Check("loading twice with no files writes nothing", r.Writes == 0 && r.Files.Count == 0 && s.State == StoreState.Absent);

        // valid main
        MindVals mine = new MindVals(new float[] { 0.47f, 0.70f, 0.50f, 0.80f, 0.60f, 0.65f, 0.35f, 0.45f, 0.40f });
        r = new Rig();
        r.Files[path] = Format(MakeDoc(c, u, 3, mine, false));
        s = new MindStore(r.Io());
        Check("valid main: Load returns true", s.Load(DIR, c, u, SeedVals()));
        Check("valid main: State Loaded", s.State == StoreState.Loaded);
        Check("valid main: its values, not the seed", NearAll(s.Current, mine) && !NearAll(s.Current, SeedVals()));
        Check("valid main: Rev 3", s.Rev == 3);
        Check("valid main: not from the .bak", !s.FromBak);
        string before = r.Files[path];
        s.Load(DIR, c, u, SeedVals());
        Check("loading the same save twice writes nothing", r.Writes == 0 && r.Files.Count == 1 && r.Files[path] == before);

        // torn main + valid .bak
        r = new Rig();
        string good = Format(MakeDoc(c, u, 4, mine, false));
        r.Files[path] = good.Substring(0, good.Length / 2);
        r.Files[path + ".bak"] = good;
        s = new MindStore(r.Io());
        Check("torn main, valid .bak: Load returns true", s.Load(DIR, c, u, SeedVals()));
        Check("torn main, valid .bak: Loaded from the .bak", s.State == StoreState.Loaded && s.FromBak && NearAll(s.Current, mine) && s.Rev == 4);
        Check("torn main, valid .bak: nothing written at load", r.Writes == 0 && r.Files[path] == good.Substring(0, good.Length / 2));

        // only a .bak
        r = new Rig();
        r.Files[path + ".bak"] = good;
        s = new MindStore(r.Io());
        s.Load(DIR, c, u, SeedVals());
        Check("no main, valid .bak: Loaded from the .bak", s.State == StoreState.Loaded && s.FromBak && r.Writes == 0);

        // both torn
        r = new Rig();
        r.Files[path] = good.Substring(0, good.Length / 3);
        r.Files[path + ".bak"] = good.Substring(0, good.Length / 2);
        s = new MindStore(r.Io());
        Check("both torn: Load returns false", !s.Load(DIR, c, u, SeedVals()));
        Check("both torn: State Unreadable", s.State == StoreState.Unreadable);
        Check("both torn: LastError says why", s.LastError != null && s.LastError.Length > 0);
        Check("both torn: nothing written, both files untouched",
            r.Writes == 0 && r.Files[path] == good.Substring(0, good.Length / 3) && r.Files[path + ".bak"] == good.Substring(0, good.Length / 2));
        Check("Unreadable has no current values", s.Current == null);

        // a main that belongs to another pair
        r = new Rig();
        r.Files[path] = Format(MakeDoc("Lilly", u, 2, mine, false));
        s = new MindStore(r.Io());
        Check("a main of another character is invalid", !s.Load(DIR, c, u, SeedVals()) && s.State == StoreState.Unreadable && r.Writes == 0);
        r = new Rig();
        r.Files[path] = Format(MakeDoc(c, "Someone", 2, mine, false));
        r.Files[path + ".bak"] = good;
        s = new MindStore(r.Io());
        s.Load(DIR, c, u, SeedVals());
        Check("a main of another user falls back to a valid .bak", s.State == StoreState.Loaded && s.FromBak && s.Rev == 4);

        // validation of the values and the version
        Check("Valid: a good doc", MindStore.Valid(MakeDoc(c, u, 0, mine, false), c, u));
        Check("Valid: null", !MindStore.Valid(null, c, u));
        MindDoc d = MakeDoc(c, u, 0, mine, false);
        d.V = 2;
        Check("Valid: another version", !MindStore.Valid(d, c, u));
        Check("Valid: a value above 1", !MindStore.Valid(MakeDoc(c, u, 0, Bump(mine, 3, 0.5f), false), c, u));
        Check("Valid: a value below 0", !MindStore.Valid(MakeDoc(c, u, 0, Bump(mine, 3, -1.0f), false), c, u));
        Check("Valid: NaN", !MindStore.Valid(MakeDoc(c, u, 0, Bump(mine, 3, float.NaN), false), c, u));
        Check("Valid: infinity", !MindStore.Valid(MakeDoc(c, u, 0, Bump(mine, 3, float.PositiveInfinity), false), c, u));
        Check("Valid: a negative rev", !MindStore.Valid(MakeDoc(c, u, -1, mine, false), c, u));
        Check("Valid: eight values", !MindStore.Valid(MakeDoc(c, u, 0, new MindVals(new float[8]), false), c, u));
        Check("Valid: no values", !MindStore.Valid(MakeDoc(c, u, 0, null, false), c, u));
        r = new Rig();
        r.Files[path] = Format(MakeDoc(c, u, 1, Bump(mine, 0, 5f), false));
        s = new MindStore(r.Io());
        Check("a main with a value above 1 is not trusted", !s.Load(DIR, c, u, SeedVals()) && s.State == StoreState.Unreadable && r.Writes == 0);

        // an IO that throws on read does not make a store that writes
        r = new Rig();
        r.Files[path] = good;
        MindIO io = r.Io();
        io.Read = delegate(string p) { throw new Exception("locked (test)"); };
        s = new MindStore(io);
        Check("a read that throws is Unreadable, not Absent", !s.Load(DIR, c, u, SeedVals()) && s.State == StoreState.Unreadable && r.Writes == 0);

        // a directory with a trailing slash joins once
        r = new Rig();
        s = new MindStore(r.Io());
        s.Load(DIR + "/", c, u, SeedVals());
        Check("a trailing slash on the directory is not doubled", s.Path == path);
    }

    // ---------------------------------------------------------------- Task 2: write side
    static int MainWrites(Rig r, string path)
    {
        int n = 0;
        for (int i = 0; i < r.Log.Count; i++) if (r.Log[i] == path) n++;
        return n;
    }

    // a store loaded from a valid save of this pair (rev, values, hold), with the write log cleared
    static MindStore NewLoaded(Rig r, int rev, MindVals vals, bool hold)
    {
        r.Files[PathOf("Eva", "Alex")] = Format(MakeDoc("Eva", "Alex", rev, vals, hold));
        MindStore s = new MindStore(r.Io());
        s.Load(DIR, "Eva", "Alex", SeedVals());
        r.Log.Clear();
        return s;
    }

    static MindStore Fresh(Rig r)
    {
        MindStore s = new MindStore(r.Io());
        s.Load(DIR, "Eva", "Alex", SeedVals());
        return s;
    }

    static void TestRefusals()
    {
        string why;
        MindEvent ev = new MindEvent();
        ev.By = "her"; ev.Kind = "no"; ev.Text = "x";

        // NotRequested
        Rig r = new Rig();
        MindStore s = new MindStore(r.Io());
        Check("NotRequested: ApplySet refused with 'state'", !s.ApplySet(0, SeedVals(), out why) && why == "state");
        Check("NotRequested: LabSet refused", !s.LabSet(Bump(SeedVals(), 0, 0.1f), "t"));
        Check("NotRequested: SetHold refused", !s.SetHold(true));
        Check("NotRequested: AddEvent refused", !s.AddEvent(ev));
        Check("NotRequested: nothing written", r.Writes == 0 && r.Files.Count == 0);

        // Unreadable: both files torn
        r = new Rig();
        string good = Format(MakeDoc("Eva", "Alex", 4, SeedVals(), false));
        string p = PathOf("Eva", "Alex");
        r.Files[p] = good.Substring(0, good.Length / 3);
        r.Files[p + ".bak"] = good.Substring(0, good.Length / 2);
        s = Fresh(r);
        Check("Unreadable: State", s.State == StoreState.Unreadable);
        Check("Unreadable: ApplySet refused with 'state'", !s.ApplySet(0, Bump(SeedVals(), 0, 0.1f), out why) && why == "state");
        Check("Unreadable: LabSet refused", !s.LabSet(Bump(SeedVals(), 0, 0.1f), "t"));
        Check("Unreadable: SetHold refused", !s.SetHold(true));
        Check("Unreadable: AddEvent refused", !s.AddEvent(ev));
        Check("Unreadable: nothing written, both files as they were",
            r.Writes == 0 && r.Files[p] == good.Substring(0, good.Length / 3) && r.Files[p + ".bak"] == good.Substring(0, good.Length / 2));
    }

    static void TestFirstWrite()
    {
        string why;
        string p = PathOf("Eva", "Alex");
        MindVals mine = Bump(SeedVals(), 0, -0.28f);

        // a set that changes nothing creates nothing
        Rig r = new Rig();
        MindStore s = Fresh(r);
        Check("Absent: a set equal to the seed is accepted as 'same'", s.ApplySet(0, SeedVals(), out why) && why == "same");
        Check("Absent: ... and writes nothing", r.Writes == 0 && r.Files.Count == 0 && s.State == StoreState.Absent);
        Check("Absent: a set within 0.0005 of the seed is 'same'", s.ApplySet(0, Bump(SeedVals(), 3, 0.0003f), out why) && why == "same" && r.Writes == 0);
        Check("Absent: a stale rev is refused with 'rev' and writes nothing", !s.ApplySet(5, mine, out why) && why == "rev" && r.Writes == 0);
        Check("Absent: values out of range are refused with 'values'", !s.ApplySet(0, Bump(SeedVals(), 0, 2f), out why) && why == "values" && r.Writes == 0);
        Check("Absent: SetHold(false) changes nothing and writes nothing", s.SetHold(false) && r.Writes == 0 && s.State == StoreState.Absent);

        // the first real change: one write, the main file only
        Check("Absent: a changed set is accepted", s.ApplySet(0, mine, out why) && why == "ok");
        Check("Absent: exactly one write, the main file (no .bak yet)", r.Writes == 1 && r.Log[0] == p && !r.Files.ContainsKey(p + ".bak"));
        Check("Absent -> Loaded", s.State == StoreState.Loaded);
        Check("first write: rev 1", s.Rev == 1 && s.Doc.Rev == 1);
        Check("first write: her values are the set's", NearAll(s.Current, mine));
        Check("first write: the doc carries the seed and its hash", NearAll(s.Doc.Seed, SeedVals()) && s.Doc.SeedHash == MindNames.SeedHash(SeedVals()));
        Check("first write: the key is stored inside", s.Doc.C == "Eva" && s.Doc.U == "Alex" && s.Doc.V == 1);
        Check("first write: Saved comes from the clock", Regex.IsMatch(s.Doc.Saved, @"^2026-11-23T\d\d:\d\d:\d\d$"));
        MindStore again = Fresh(r);
        Check("first write: a fresh load reads it back", again.State == StoreState.Loaded && NearAll(again.Current, mine) && again.Rev == 1 && !again.FromBak);

        // SetHold from Absent is a real change and keeps the seed values as hers
        r = new Rig();
        s = Fresh(r);
        Check("Absent: SetHold(true) is accepted", s.SetHold(true));
        Check("Absent: SetHold(true) wrote the main file once", r.Writes == 1 && r.Log[0] == p && s.State == StoreState.Loaded && s.Doc.Hold);
        Check("Absent: SetHold(true) leaves her values at the seed", NearAll(s.Current, SeedVals()));
    }

    static void TestTwoSlot()
    {
        string why;
        string p = PathOf("Eva", "Alex");
        MindVals old = SeedVals();
        MindVals v1 = Bump(old, 0, -0.10f);
        MindVals v2 = Bump(v1, 1, 0.10f);

        // order and content of the two slots
        Rig r = new Rig();
        MindStore s = NewLoaded(r, 3, old, false);
        string text0 = r.Files[p];
        Check("Loaded: a changed set is accepted", s.ApplySet(3, v1, out why) && why == "ok");
        Check("Loaded: two writes, .bak first, then the main file", r.Writes == 2 && r.Log[0] == p + ".bak" && r.Log[1] == p);
        Check("the .bak holds the previous text exactly", r.Files[p + ".bak"] == text0);
        Check("rev went 3 -> 4", s.Rev == 4);
        string text1 = r.Files[p];
        Check("the main file holds the new values", NearAll(Parse(text1).Vals, v1));
        r.Log.Clear();
        Check("a second change is accepted", s.ApplySet(4, v2, out why) && why == "ok");
        Check("the .bak now holds the first change's text", r.Files[p + ".bak"] == text1 && NearAll(Parse(r.Files[p + ".bak"]).Vals, v1));
        Check("a fresh load returns the latest", NearAll(Fresh(r).Current, v2) && Fresh(r).Rev == 5);

        // VaM dies after the .bak write, before the main write
        r = new Rig();
        s = NewLoaded(r, 3, old, false);
        text0 = r.Files[p];
        r.ArmThrow(2);
        Check("a main write that throws: the set is refused", !s.ApplySet(3, v1, out why));
        Check("a main write that throws: why is 'io'", why == "io");
        Check("a main write that throws: only the .bak was written", r.Writes == 1 && r.Log[0] == p + ".bak");
        Check("a main write that throws: both files hold the previous good text", r.Files[p] == text0 && r.Files[p + ".bak"] == text0);
        Check("a main write that throws: the store still has the previous values and rev", NearAll(s.Current, old) && s.Rev == 3);
        Check("a main write that throws: LastError says so", s.LastError.Length > 0);
        MindStore after = Fresh(r);
        Check("the next load returns the previous good values", after.State == StoreState.Loaded && NearAll(after.Current, old) && after.Rev == 3);
        r.Disarm();
        Check("the store is still usable: the same set now works", s.ApplySet(3, v1, out why) && why == "ok" && s.Rev == 4);

        // VaM dies in the middle of the main write: a torn main file, the .bak holds the last good text
        r = new Rig();
        s = NewLoaded(r, 3, old, false);
        r.ArmTear(2);
        Check("a torn main write: the set is refused", !s.ApplySet(3, v1, out why));
        after = Fresh(r);
        Check("a torn main write: the next load returns the .bak's values", after.State == StoreState.Loaded && after.FromBak && NearAll(after.Current, old) && after.Rev == 3);
        Check("a torn main write: that load wrote nothing", r.Writes == 1);

        // the .bak write itself fails: nothing else is written
        r = new Rig();
        s = NewLoaded(r, 3, old, false);
        text0 = r.Files[p];
        r.ArmThrow(1);
        Check("a .bak write that throws: refused, main not touched", !s.ApplySet(3, v1, out why) && r.Writes == 0 && r.Files[p] == text0 && !r.Files.ContainsKey(p + ".bak"));

        // after a load that fell back to the .bak, the next write keeps a valid .bak
        r = new Rig();
        string good = Format(MakeDoc("Eva", "Alex", 4, old, false));
        r.Files[p] = good.Substring(0, good.Length / 2);
        r.Files[p + ".bak"] = good;
        s = Fresh(r);
        r.Log.Clear();
        Check("loaded from the .bak: a change is accepted against its rev", s.ApplySet(4, v1, out why) && why == "ok" && s.Rev == 5);
        Check("loaded from the .bak: the .bak still holds the last good text", r.Files[p + ".bak"] == good && NearAll(Parse(r.Files[p]).Vals, v1));
    }

    static void TestRevGuard()
    {
        string why;
        MindVals old = SeedVals();
        MindVals v1 = Bump(old, 0, -0.10f);

        Rig r = new Rig();
        MindStore s = NewLoaded(r, 3, old, false);
        Check("stale rev (behind) is refused with 'rev'", !s.ApplySet(2, v1, out why) && why == "rev");
        Check("rev ahead of the file is refused with 'rev'", !s.ApplySet(4, v1, out why) && why == "rev");
        Check("a refused set writes nothing and changes nothing", r.Writes == 0 && s.Rev == 3 && NearAll(s.Current, old));
        Check("the same values with a stale rev are still refused (the guard comes first)", !s.ApplySet(2, old, out why) && why == "rev");
        Check("same values (within 0.0005) at the right rev: true, 'same', no write",
            s.ApplySet(3, Bump(old, 2, 0.0004f), out why) && why == "same" && r.Writes == 0 && s.Rev == 3);
        Check("a difference over 0.0005 counts as a change", s.ApplySet(3, Bump(old, 2, 0.001f), out why) && why == "ok" && s.Rev == 4);
        Check("values out of range: refused with 'values'", !s.ApplySet(4, Bump(old, 0, 2f), out why) && why == "values");
        Check("eight values: refused with 'values'", !s.ApplySet(4, new MindVals(new float[8]), out why) && why == "values");
        Check("null values: refused with 'values'", !s.ApplySet(4, null, out why) && why == "values");

        // the rev is compared modulo 100 (the script gets two digits)
        r = new Rig();
        s = NewLoaded(r, 101, old, false);
        Check("rev 101: a set carrying 101 is refused", !s.ApplySet(101, v1, out why) && why == "rev");
        Check("rev 101: a set carrying 1 is accepted", s.ApplySet(1, v1, out why) && why == "ok" && s.Rev == 102);

        // a Lab edit makes an older script set stale (T-01-17)
        r = new Rig();
        s = NewLoaded(r, 7, old, false);
        Check("the Lab sets a value", s.LabSet(Bump(old, 4, 0.2f), "pride 0.60 -> 0.80"));
        Check("a script set made before the Lab edit is now refused", !s.ApplySet(7, v1, out why) && why == "rev");
        Check("the Lab's value is still there", Near(s.Current.V[4], 0.80f));
    }

    static void TestHold()
    {
        string why;
        string p = PathOf("Eva", "Alex");
        MindVals old = SeedVals();
        MindVals v1 = Bump(old, 0, -0.10f);

        Rig r = new Rig();
        MindStore s = NewLoaded(r, 3, old, false);
        Check("SetHold(true) is accepted", s.SetHold(true));
        Check("SetHold(true) saved once", MainWrites(r, p) == 1 && s.Hold && s.Rev == 4);
        Check("SetHold(true) when already on: accepted", s.SetHold(true));
        Check("SetHold(true) when already on: no write, no rev change", MainWrites(r, p) == 1 && r.Writes == 2 && s.Rev == 4);
        Check("hold is persisted: a fresh load reads it", Fresh(r).Hold);

        Check("hold on: a set that changes a value is refused with 'hold'", !s.ApplySet(4, v1, out why) && why == "hold");
        Check("hold on: nothing written, values kept", MainWrites(r, p) == 1 && NearAll(s.Current, old) && s.Rev == 4);
        Check("hold on: a set with the same values is 'same'", s.ApplySet(4, old, out why) && why == "same" && MainWrites(r, p) == 1);
        Check("hold on: a stale rev is still 'rev'", !s.ApplySet(3, v1, out why) && why == "rev");

        Check("hold on: LabSet is applied", s.LabSet(v1, "trust 0.75 -> 0.65"));
        Check("hold on: the Lab's value is in", NearAll(s.Current, v1) && MainWrites(r, p) == 2 && s.Rev == 5);
        // 24 Nov (D-20): SetHold(true) now adds the user's hold_on event, so the log holds hold_on, lab_set and this one
        Check("hold on: AddEvent still works (hold freezes only the nine values)", s.AddEvent(new MindEvent()) && s.Doc.Events.Count == 3);

        Check("SetHold(false) is accepted and saved", s.SetHold(false) && !s.Hold);
        Check("hold off: the script's set is accepted again", s.ApplySet(s.Rev % 100, Bump(v1, 1, 0.1f), out why) && why == "ok");
    }

    static void TestLabSet()
    {
        string p = PathOf("Eva", "Alex");
        MindVals old = SeedVals();
        MindVals v1 = Bump(old, 3, -0.30f);

        Rig r = new Rig();
        MindStore s = NewLoaded(r, 3, old, false);
        Check("LabSet with a change is applied", s.LabSet(v1, "familiarity 0.80 -> 0.50"));
        Check("LabSet saved with two writes (.bak, main)", r.Writes == 2 && r.Log[0] == p + ".bak" && r.Log[1] == p);
        Check("LabSet bumped the rev", s.Rev == 4);
        Check("LabSet added one event", s.Doc.Events.Count == 1);
        MindEvent e = s.Doc.Events[0];
        Check("LabSet event is by 'you'", e.By == "you");
        Check("LabSet event kind is 'lab_set'", e.Kind == "lab_set");
        Check("LabSet event carries the caller's text", e.Text == "familiarity 0.80 -> 0.50");
        Check("LabSet event has a time", Regex.IsMatch(e.At, @"^2026-11-23T\d\d:\d\d:\d\d$"));
        Check("no event of hers was made by the Lab", s.Doc.Events.FindAll(delegate(MindEvent x) { return x.By == "her"; }).Count == 0);
        MindStore again = Fresh(r);
        Check("a fresh load keeps the event as the user's", again.Doc.Events.Count == 1 && again.Doc.Events[0].By == "you" && again.Doc.Events[0].Kind == "lab_set");

        r.Log.Clear();
        Check("LabSet with the same values: accepted", s.LabSet(v1, "nothing"));
        Check("LabSet with the same values: no write, no event, no rev", r.Writes == 0 && s.Doc.Events.Count == 1 && s.Rev == 4);
        Check("LabSet with values out of range: refused", !s.LabSet(Bump(v1, 0, 3f), "bad") && r.Writes == 0);
        Check("LabSet with null values: refused", !s.LabSet(null, "bad") && r.Writes == 0);

        // from Absent: makes the file with the seed beside her values
        r = new Rig();
        s = Fresh(r);
        Check("Absent: LabSet is applied", s.LabSet(v1, "set"));
        Check("Absent: LabSet wrote the main file once, and the doc has the seed and the user's event",
            r.Writes == 1 && r.Log[0] == p && s.State == StoreState.Loaded && NearAll(s.Doc.Seed, old) && s.Doc.Events.Count == 1 && s.Doc.Events[0].By == "you");
    }

    static MindEvent Ev(string by, string text)
    {
        MindEvent e = new MindEvent();
        e.By = by; e.Kind = "test"; e.Text = text;
        return e;
    }

    static int CountBy(MindStore s, string by)
    {
        int n = 0;
        for (int i = 0; i < s.Doc.Events.Count; i++) if (s.Doc.Events[i].By == by) n++;
        return n;
    }

    static void TestEvents()
    {
        Rig r = new Rig();
        MindStore s = NewLoaded(r, 0, SeedVals(), false);
        Check("AddEvent with null: refused", !s.AddEvent(null));
        Check("AddEvent is accepted and saved", s.AddEvent(Ev("her", "first")) && s.Doc.Events.Count == 1 && s.Rev == 1);
        Check("AddEvent gets a time when it has none", Regex.IsMatch(s.Doc.Events[0].At, @"^2026-11-23T\d\d:\d\d:\d\d$"));

        // the cap: 150 of yours, then 100 of hers = 250 > 200: the oldest of hers go first
        r = new Rig();
        s = NewLoaded(r, 0, SeedVals(), false);
        for (int i = 0; i < 150; i++) s.AddEvent(Ev("you", "y" + i));
        for (int i = 0; i < 100; i++) s.AddEvent(Ev("her", "h" + i));
        Check("past 200 the log is cut to 200", s.Doc.Events.Count == 200);
        Check("every entry of the user's is kept", CountBy(s, "you") == 150);
        Check("the oldest of hers went first", CountBy(s, "her") == 50 && s.Doc.Events.Find(delegate(MindEvent x) { return x.By == "her"; }).Text == "h50");
        Check("the newest of hers is kept", s.Doc.Events[s.Doc.Events.Count - 1].Text == "h99");
        Check("the order of the rest is kept", s.Doc.Events[0].Text == "y0");

        // the user's entries are never dropped, even past 200
        for (int i = 0; i < 100; i++) s.AddEvent(Ev("you", "z" + i));
        Check("every entry of hers has gone and the user's are all kept", CountBy(s, "her") == 0 && CountBy(s, "you") == 250 && s.Doc.Events.Count == 250);
        Check("the oldest of the user's is still there", s.Doc.Events[0].Text == "y0");
        Check("the saved file holds them too", Fresh(r).Doc.Events.Count == 250);
    }

    // ================================================================ plan 01-09: the safety net (24 Nov)
    // Values that differ from the seed in every one of the nine places, so a store that wrote the seed would be seen at once.
    static MindVals Mine()
    {
        return new MindVals(new float[] { 0.47f, 0.52f, 0.31f, 0.66f, 0.21f, 0.88f, 0.12f, 0.93f, 0.28f });
    }

    static MindVals Other()
    {
        return new MindVals(new float[] { 0.10f, 0.20f, 0.30f, 0.40f, 0.50f, 0.15f, 0.25f, 0.35f, 0.45f });
    }

    static string SessionOf(string path) { return path + ".session.json"; }
    static string PreOf(string path) { return path + ".prereset.json"; }

    static List<string> KeysStarting(Rig r, string prefix)
    {
        List<string> k = new List<string>();
        foreach (KeyValuePair<string, string> kv in r.Files) if (kv.Key.StartsWith(prefix)) k.Add(kv.Key);
        return k;
    }

    static MindEvent Last(MindStore s) { return s.Doc.Events[s.Doc.Events.Count - 1]; }

    // D-14: the copy of her nine values taken once per chat run, beside the save and never in it
    static void TestSession()
    {
        string p = PathOf("Eva", "Alex");
        string sp = SessionOf(p);
        string why;

        Rig r = new Rig();
        MindStore s = NewLoaded(r, 3, Mine(), false);
        string main0 = r.Files[p];
        Check("TakeSession (Loaded, a new run) is accepted", s.TakeSession("run1"));
        Check("TakeSession wrote exactly one file, the session sidecar", r.Writes == 1 && r.Log[0] == sp);
        Check("TakeSession did not touch the main file, made no .bak, bumped no rev", r.Files[p] == main0 && !r.Files.ContainsKey(p + ".bak") && s.Rev == 3);
        MindDoc side = Parse(r.Files[sp]);
        Check("the sidecar holds the key, the run, the time and her nine values",
            side != null && side.C == "Eva" && side.U == "Alex" && side.Run == "run1" && NearAll(side.Vals, Mine())
            && Regex.IsMatch(side.Saved, @"^2026-11-23T\d\d:\d\d:\d\d$"));
        Check("the main save never carries a run", s.Doc.Run == "" && Parse(r.Files[p]).Run == "");

        Check("the same run again: accepted, nothing written", s.TakeSession("run1") && r.Writes == 1);
        Check("a change in the chat does not rewrite the session copy", s.LabSet(Bump(Mine(), 4, 0.3f), "x"));
        r.Log.Clear();
        Check("same run after a change: still nothing written", s.TakeSession("run1") && r.Writes == 0);
        Check("... and the sidecar still holds the values from the chat's start", NearAll(Parse(r.Files[sp]).Vals, Mine()));

        MindStore again = Fresh(r);       // the plugin was reloaded in the middle of this chat
        r.Log.Clear();
        Check("a reloaded plugin, same run: the sidecar already says run1, nothing written", again.TakeSession("run1") && r.Writes == 0);

        Check("a new run: the copy is taken again, now with the current values", s.TakeSession("run2") && r.Writes == 1 && r.Log[0] == sp);
        Check("... the sidecar says run2 and holds the current values", Parse(r.Files[sp]).Run == "run2" && NearAll(Parse(r.Files[sp]).Vals, s.Current));

        // no save yet: nothing to copy, nothing written, and the run is remembered as 'began without a save'
        r = new Rig();
        s = Fresh(r);
        Check("Absent: TakeSession copies nothing", !s.TakeSession("run1") && r.Writes == 0 && r.Files.Count == 0);
        Check("Absent: ... a Lab change then creates the save", s.LabSet(Mine(), "x") && s.State == StoreState.Loaded);
        r.Log.Clear();
        Check("a hello of the same run after that makes no copy (the chat did not begin with this save)", !s.TakeSession("run1") && r.Writes == 0 && !r.Files.ContainsKey(sp));
        Check("... Restore says there is no session copy", !s.RestoreSession(out why) && why == "no session copy");

        // Unreadable and NotRequested never write
        r = new Rig();
        string good = Format(MakeDoc("Eva", "Alex", 4, Mine(), false));
        r.Files[p] = good.Substring(0, good.Length / 3);
        r.Files[p + ".bak"] = good.Substring(0, good.Length / 2);
        s = Fresh(r);
        Check("Unreadable: TakeSession writes nothing", s.State == StoreState.Unreadable && !s.TakeSession("run1") && r.Writes == 0);
        r = new Rig();
        s = new MindStore(r.Io());
        Check("NotRequested: TakeSession writes nothing", !s.TakeSession("run1") && r.Writes == 0);

        // a write that fails changes nothing
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        main0 = r.Files[p];
        r.ArmThrow(1);
        Check("a sidecar write that throws: false, main untouched, store unchanged", !s.TakeSession("run1") && r.Files[p] == main0 && s.Rev == 3 && s.State == StoreState.Loaded);
        r.Disarm();
        Check("... and the next try works", s.TakeSession("run1") && r.Files.ContainsKey(sp));
    }

    // D-14: restore puts her back to the copy of this chat's start, saves at once, logs it as the user's
    static void TestRestore()
    {
        string p = PathOf("Eva", "Alex");
        string sp = SessionOf(p);
        string why;

        Rig r = new Rig();
        MindStore s = NewLoaded(r, 3, Mine(), true);
        s.TakeSession("run1");
        Check("the chat moves her", s.LabSet(Other(), "you set ..."));
        Check("hold is on before the restore", s.Hold && s.Rev == 4);
        r.Log.Clear();
        Check("RestoreSession is accepted with why 'ok'", s.RestoreSession(out why) && why == "ok");
        Check("her nine values are the copy's again", NearAll(s.Current, Mine()));
        Check("rev + 1", s.Rev == 5);
        Check("two writes, .bak first then the main file", r.Writes == 2 && r.Log[0] == p + ".bak" && r.Log[1] == p);
        Check("hold is kept as it was", s.Hold);
        MindEvent e = Last(s);
        Check("the event is the user's, kind 'restore'", e.By == "you" && e.Kind == "restore");
        Check("the event text names the time of the chat's start", Regex.IsMatch(e.Text, @"^you restored the start of this session \(10:00\)$"));
        Check("a fresh load keeps the restore", NearAll(Fresh(r).Current, Mine()) && Fresh(r).Doc.Events.Count == 2);
        r.Log.Clear();
        Check("restoring again: accepted, why 'same', nothing written", s.RestoreSession(out why) && why == "same" && r.Writes == 0 && s.Rev == 5);

        // no sidecar: nothing is written (the first-ever chat, the owner 2026-11-22)
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        Check("no session copy: false with the reason", !s.RestoreSession(out why) && why == "no session copy");
        Check("no session copy: nothing written, nothing changed", r.Writes == 0 && s.Rev == 3 && NearAll(s.Current, Mine()));

        // a sidecar of another pair, a torn sidecar, a sidecar with values out of range
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        MindDoc other = MakeDoc("Lilly", "Alex", 3, Other(), false);
        other.Run = "run1";
        r.Files[sp] = Format(other);
        Check("a sidecar of another character is refused", !s.RestoreSession(out why) && why == "no session copy" && r.Writes == 0 && NearAll(s.Current, Mine()));
        string goodSide = Format(MakeDoc("Eva", "Alex", 3, Other(), false));
        r.Files[sp] = goodSide.Substring(0, goodSide.Length / 2);
        Check("a torn sidecar is refused", !s.RestoreSession(out why) && why == "no session copy" && r.Writes == 0);
        r.Files[sp] = Format(MakeDoc("Eva", "Alex", 3, Bump(Other(), 2, 4f), false));
        Check("a sidecar with a value out of range is refused", !s.RestoreSession(out why) && why == "no session copy" && r.Writes == 0);

        // a sidecar left from an earlier run is not this chat's start when this chat has told us its run
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        MindDoc oldRun = MakeDoc("Eva", "Alex", 1, Other(), false);
        oldRun.Run = "run0";
        r.Files[sp] = Format(oldRun);
        s.TakeSession("run1");        // rewrites the sidecar for run1 (Loaded)
        Check("TakeSession replaced the older run's copy", Parse(r.Files[sp]).Run == "run1");
        r = new Rig();
        s = Fresh(r);                 // Absent at the start of run1
        r.Files[sp] = Format(oldRun);
        s.TakeSession("run1");
        s.LabSet(Mine(), "x");
        r.Log.Clear();
        Check("a chat that began without a save ignores an older run's sidecar", !s.RestoreSession(out why) && why == "no session copy" && r.Writes == 0);

        // Unreadable, NotRequested
        r = new Rig();
        string good = Format(MakeDoc("Eva", "Alex", 4, Mine(), false));
        r.Files[p] = good.Substring(0, good.Length / 3);
        r.Files[p + ".bak"] = good.Substring(0, good.Length / 2);
        r.Files[sp] = Format(MakeDoc("Eva", "Alex", 4, Other(), false));
        s = Fresh(r);
        Check("Unreadable: Restore is refused with 'state' and writes nothing", !s.RestoreSession(out why) && why == "state" && r.Writes == 0);
        r = new Rig();
        s = new MindStore(r.Io());
        Check("NotRequested: Restore is refused with 'state'", !s.RestoreSession(out why) && why == "state" && r.Writes == 0);

        // a failed write changes nothing
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        s.TakeSession("run1");
        s.LabSet(Other(), "x");
        string before = r.Files[p];
        r.ArmThrow(2);
        Check("a main write that throws: Restore refused with 'io'", !s.RestoreSession(out why) && why == "io");
        Check("... the store still has her chat values", NearAll(s.Current, Other()) && Fresh(r).Rev == 4 && r.Files[p] == before);
    }

    // D-15, D-16: reset to the card
    static void TestReset()
    {
        string p = PathOf("Eva", "Alex");
        string pre = PreOf(p);
        string why;

        // Loaded, hold on, two events of different hands
        Rig r = new Rig();
        MindStore s = NewLoaded(r, 3, Mine(), true);
        s.AddEvent(Ev("her", "she said no"));
        s.LabSet(Other(), "you set ...");
        MindVals beforeReset = s.Current.Clone();
        int revBefore = s.Rev;
        r.Log.Clear();
        Check("Reset is accepted with why 'ok'", s.Reset(out why) && why == "ok");
        Check("three writes in this order: the copy of the values, the .bak, the main file", r.Writes == 3 && r.Log[0] == pre && r.Log[1] == p + ".bak" && r.Log[2] == p);
        MindDoc copy = Parse(r.Files[pre]);
        Check("the pre-reset copy holds the values from before the reset", copy != null && NearAll(copy.Vals, beforeReset) && copy.C == "Eva" && copy.U == "Alex");
        Check("her values are the card's (the seed)", NearAll(s.Current, SeedVals()));
        Check("hold is kept as it was", s.Hold);
        Check("the event log is cleared to exactly one entry", s.Doc.Events.Count == 1);
        MindEvent e = s.Doc.Events[0];
        Check("the entry is the user's, kind 'reset', with the card text", e.By == "you" && e.Kind == "reset" && e.Text == "you reset Eva to her card");
        Check("the entry is dated", Regex.IsMatch(e.At, @"^2026-11-23T\d\d:\d\d:\d\d$"));
        Check("rev + 1", s.Rev == revBefore + 1);
        MindStore fresh = Fresh(r);
        Check("a fresh load reads the reset", NearAll(fresh.Current, SeedVals()) && fresh.Doc.Events.Count == 1 && fresh.Hold);
        Check("Undo is available", s.UndoAvailable && fresh.UndoAvailable);

        // no seed known: no hello seed and no seed block in the file
        r = new Rig();
        MindDoc noSeed = MakeDoc("Eva", "Alex", 3, Mine(), false);
        noSeed.Seed = null;
        r.Files[p] = Format(noSeed);
        s = new MindStore(r.Io());
        s.Load(DIR, "Eva", "Alex", null);
        Check("no seed known: Reset returns false with 'no seed'", !s.Reset(out why) && why == "no seed");
        Check("no seed known: nothing written, values kept", r.Writes == 0 && NearAll(s.Current, Mine()) && s.Rev == 3);

        // the seed from the file's seed block when the hello gave none
        r = new Rig();
        r.Files[p] = Format(MakeDoc("Eva", "Alex", 3, Mine(), false));
        s = new MindStore(r.Io());
        s.Load(DIR, "Eva", "Alex", null);
        Check("seed from the file's seed block: Reset works", s.Reset(out why) && why == "ok" && NearAll(s.Current, SeedVals()));

        // the card of today (the hello's seed) wins over the card the file was made with
        MindVals newCard = new MindVals(new float[] { 0.60f, 0.61f, 0.62f, 0.63f, 0.64f, 0.65f, 0.66f, 0.67f, 0.68f });
        r = new Rig();
        r.Files[p] = Format(MakeDoc("Eva", "Alex", 3, Mine(), false));
        s = new MindStore(r.Io());
        s.Load(DIR, "Eva", "Alex", newCard);
        Check("with a hello seed, Reset sets her to that card", s.Reset(out why) && NearAll(s.Current, newCard));
        Check("... and the file's seed block and hash follow the card", NearAll(s.Doc.Seed, newCard) && s.Doc.SeedHash == MindNames.SeedHash(newCard));

        // Reset from Absent: the first-ever chat's way back to the card (the owner 2026-11-22)
        r = new Rig();
        s = Fresh(r);
        Check("Absent: Reset is accepted", s.Reset(out why) && why == "ok");
        Check("Absent: the copy and the main file written, no .bak yet", r.Writes == 2 && r.Log[0] == pre && r.Log[1] == p && !r.Files.ContainsKey(p + ".bak"));
        Check("Absent: Loaded with the card values, hold off, one reset entry", s.State == StoreState.Loaded && NearAll(s.Current, SeedVals()) && !s.Hold && s.Doc.Events.Count == 1);

        // NotRequested
        r = new Rig();
        s = new MindStore(r.Io());
        Check("NotRequested: Reset is refused with 'state'", !s.Reset(out why) && why == "state" && r.Writes == 0);

        // a failing write: the values stay
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        string main0 = r.Files[p];
        r.ArmThrow(1);
        Check("the copy cannot be written: Reset refused with 'io', nothing else written", !s.Reset(out why) && why == "io" && r.Writes == 0 && r.Files[p] == main0 && NearAll(s.Current, Mine()));
        r.Disarm();
        r.ArmThrow(3);
        Check("the main write throws: Reset refused with 'io', her values stay", !s.Reset(out why) && why == "io" && NearAll(s.Current, Mine()) && s.Rev == 3 && Fresh(r).Rev == 3);
    }

    static void TestUndo()
    {
        string p = PathOf("Eva", "Alex");
        string pre = PreOf(p);
        string why;

        Rig r = new Rig();
        MindStore s = NewLoaded(r, 3, Mine(), false);
        s.AddEvent(Ev("her", "she said no"));
        Check("no reset yet: Undo is not available", !s.UndoAvailable);
        r.Log.Clear();
        Check("no reset copy: UndoReset returns false with the reason", !s.UndoReset(out why) && why == "no reset copy" && r.Writes == 0);
        s.Reset(out why);
        Check("after Reset her values are the card's", NearAll(s.Current, SeedVals()));
        Check("Hold turned on after the reset", s.SetHold(true) && s.Hold);
        int rev = s.Rev;
        r.Log.Clear();
        Check("UndoReset is accepted with why 'ok'", s.UndoReset(out why) && why == "ok");
        Check("her values from before the reset are back", NearAll(s.Current, Mine()));
        Check("rev + 1", s.Rev == rev + 1);
        Check("hold is kept as it is now", s.Hold);
        Check("the log is her earlier entry, the reset entry and the undo entry, in that order",
            s.Doc.Events.Count == 4 && s.Doc.Events[0].Text == "she said no" && s.Doc.Events[1].Kind == "reset" && s.Doc.Events[2].Kind == "hold_on" && s.Doc.Events[3].Kind == "undo_reset");
        MindEvent e = Last(s);
        Check("the undo entry is the user's with the plain text", e.By == "you" && e.Text == "you undid the reset");
        Check("the .bak is written before the main file", r.Log[0] == p + ".bak" && r.Log[1] == p);
        Check("a fresh load keeps the undone values", NearAll(Fresh(r).Current, Mine()));
        Check("the copy is used up: Undo is no longer available", !s.UndoAvailable && !Fresh(r).UndoAvailable);
        r.Log.Clear();
        Check("a second undo: false, nothing written", !s.UndoReset(out why) && why == "no reset copy" && r.Writes == 0 && NearAll(s.Current, Mine()));

        // a plugin that was reloaded after a reset still undoes it
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        s.Reset(out why);
        MindStore reloaded = Fresh(r);
        Check("a reloaded plugin: Undo is still available", reloaded.UndoAvailable);
        Check("... and it brings the values back", reloaded.UndoReset(out why) && NearAll(reloaded.Current, Mine()));

        // a copy of another pair, a torn copy
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        r.Files[pre] = Format(MakeDoc("Lilly", "Alex", 3, Other(), false));
        Check("a pre-reset copy of another character is refused", !s.UndoAvailable && !s.UndoReset(out why) && why == "no reset copy" && r.Writes == 0);
        string good = Format(MakeDoc("Eva", "Alex", 3, Other(), false));
        r.Files[pre] = good.Substring(0, good.Length / 2);
        s = Fresh(r);
        Check("a torn pre-reset copy is refused", !s.UndoReset(out why) && why == "no reset copy" && r.Writes == 0);

        // Unreadable, NotRequested
        r = new Rig();
        good = Format(MakeDoc("Eva", "Alex", 4, Mine(), false));
        r.Files[p] = good.Substring(0, good.Length / 3);
        r.Files[p + ".bak"] = good.Substring(0, good.Length / 2);
        r.Files[pre] = Format(MakeDoc("Eva", "Alex", 4, Other(), false));
        s = Fresh(r);
        Check("Unreadable: Undo is refused with 'state' and writes nothing", !s.UndoReset(out why) && why == "state" && r.Writes == 0);
        r = new Rig();
        s = new MindStore(r.Io());
        Check("NotRequested: Undo is refused with 'state'", !s.UndoReset(out why) && why == "state" && r.Writes == 0);

        // a failed write changes nothing and keeps the copy
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        s.Reset(out why);
        string before = r.Files[p];
        r.Log.Clear();
        r.ArmThrow(2);
        Check("a main write that throws: Undo refused with 'io'", !s.UndoReset(out why) && why == "io");
        Check("... her values stay the card's and the copy is still there", NearAll(s.Current, SeedVals()) && r.Files[p] == before && s.UndoAvailable);
    }

    // MIND-03: a save that cannot be read is left only through Reset, and the broken files are kept
    static void TestUnreadableReset()
    {
        string p = PathOf("Eva", "Alex");
        string why;
        Rig r = new Rig();
        string good = Format(MakeDoc("Eva", "Alex", 4, Mine(), false));
        string tornMain = good.Substring(0, good.Length / 3);
        string tornBak = good.Substring(0, good.Length / 2);
        r.Files[p] = tornMain;
        r.Files[p + ".bak"] = tornBak;
        MindStore s = Fresh(r);
        Check("setup: the save is Unreadable", s.State == StoreState.Unreadable);
        Check("Unreadable: no other method writes", !s.RestoreSession(out why) && !s.UndoReset(out why) && !s.TakeSession("run1") && !s.SetHold(true) && r.Writes == 0);
        Check("Unreadable: Reset is accepted", s.Reset(out why) && why == "ok");
        Check("the first two writes keep the broken files aside",
            r.Log.Count >= 3 && r.Log[0].StartsWith(p + ".broken-") && r.Log[1].StartsWith(p + ".bak.broken-"));
        Check("the aside names carry a stamp", Regex.IsMatch(r.Log[0].Substring(p.Length), @"^\.broken-\d{8}-\d{6}$") && Regex.IsMatch(r.Log[1].Substring(p.Length), @"^\.bak\.broken-\d{8}-\d{6}$"));
        Check("the broken main is kept byte for byte", r.Files[r.Log[0]] == tornMain);
        Check("the broken .bak is kept byte for byte", r.Files[r.Log[1]] == tornBak);
        Check("then the new main is written last", r.Log[r.Log.Count - 1] == p && r.Files[p] != tornMain);
        Check("State Loaded with the card values, hold off, one reset entry", s.State == StoreState.Loaded && NearAll(s.Current, SeedVals()) && !s.Hold && s.Doc.Events.Count == 1 && s.Doc.Events[0].Kind == "reset");
        Check("no copy of unknown values was made", !r.Files.ContainsKey(PreOf(p)) && !s.UndoAvailable);
        Check("a fresh load reads the new save", Fresh(r).State == StoreState.Loaded && NearAll(Fresh(r).Current, SeedVals()));
        Check("the next change keeps a good .bak", s.LabSet(Mine(), "x") && Parse(r.Files[p + ".bak"]) != null);

        // an older pre-reset copy must not be undoable after an unreadable-save reset (it would put old values on a new file)
        r = new Rig();
        r.Files[p] = tornMain;
        r.Files[p + ".bak"] = tornBak;
        r.Files[PreOf(p)] = Format(MakeDoc("Eva", "Alex", 2, Other(), false));
        s = Fresh(r);
        Check("an older copy is there before the reset", s.UndoAvailable);
        s.Reset(out why);
        Check("after an unreadable-save reset the older copy cannot be undone", !s.UndoAvailable && !Fresh(r).UndoAvailable && !s.UndoReset(out why));

        // the copy aside cannot be written: nothing is changed
        r = new Rig();
        r.Files[p] = tornMain;
        r.Files[p + ".bak"] = tornBak;
        s = Fresh(r);
        r.ArmThrow(1);
        Check("the aside write throws: Reset refused with 'io'", !s.Reset(out why) && why == "io");
        Check("... both broken files untouched, still Unreadable, nothing else written", r.Files[p] == tornMain && r.Files[p + ".bak"] == tornBak && s.State == StoreState.Unreadable && r.Writes == 0);
        r.Disarm();
        r.ArmThrow(3);
        Check("the new main write throws: Reset refused with 'io'", !s.Reset(out why) && why == "io" && s.State == StoreState.Unreadable);
        Check("... the broken files are still there under their own names", r.Files[p + ".bak"] == tornBak && KeysStarting(r, p + ".broken-").Count >= 1);

        // a file that cannot even be read cannot be kept aside, so it is not replaced
        r = new Rig();
        r.Files[p] = good;
        MindIO io = r.Io();
        io.Read = delegate(string x) { throw new Exception("locked (test)"); };
        s = new MindStore(io);
        s.Load(DIR, "Eva", "Alex", SeedVals());
        Check("a locked save is Unreadable", s.State == StoreState.Unreadable);
        Check("a file that cannot be read cannot be put aside: Reset refused with 'io', nothing written", !s.Reset(out why) && why == "io" && r.Writes == 0 && r.Files[p] == good);

        // no seed: nothing happens
        r = new Rig();
        r.Files[p] = tornMain;
        r.Files[p + ".bak"] = tornBak;
        s = new MindStore(r.Io());
        s.Load(DIR, "Eva", "Alex", null);
        Check("Unreadable with no seed: Reset refused with 'no seed', nothing written", !s.Reset(out why) && why == "no seed" && r.Writes == 0);

        // only a torn main with no .bak at all: one file aside, no empty one
        r = new Rig();
        r.Files[p] = tornMain;
        s = Fresh(r);
        Check("only a main file: it is kept aside and no .bak copy is invented", s.Reset(out why) && KeysStarting(r, p + ".broken-").Count == 1 && KeysStarting(r, p + ".bak.broken-").Count == 0);
    }

    // D-00c: Reset is the only thing that ever writes the card's values as hers
    static void TestSeedOnlyByReset()
    {
        string why;
        MindVals seed = SeedVals();
        Rig r = new Rig();
        MindStore s = NewLoaded(r, 3, Mine(), false);
        Check("setup: her values are not the card's anywhere", MindVals.Changed(Mine(), seed, 0.0005f).Count == 9);
        Check("TakeSession keeps them", s.TakeSession("run1") && MindVals.Changed(s.Current, seed, 0.0005f).Count == 9);
        Check("ApplySet keeps them off the seed", s.ApplySet(3, Other(), out why) && MindVals.Changed(s.Current, seed, 0.0005f).Count == 9);
        Check("LabSet keeps them off the seed", s.LabSet(Mine(), "x") && MindVals.Changed(s.Current, seed, 0.0005f).Count == 9);
        Check("SetHold keeps them off the seed", s.SetHold(true) && s.SetHold(false) && MindVals.Changed(s.Current, seed, 0.0005f).Count == 9);
        Check("AddEvent keeps them off the seed", s.AddEvent(Ev("her", "x")) && MindVals.Changed(s.Current, seed, 0.0005f).Count == 9);
        Check("RestoreSession keeps them off the seed", s.LabSet(Other(), "y") && s.RestoreSession(out why) && MindVals.Changed(s.Current, seed, 0.0005f).Count == 9);
        Check("a failed UndoReset keeps them off the seed", !s.UndoReset(out why) && MindVals.Changed(s.Current, seed, 0.0005f).Count == 9);
        Check("the stored document agrees (never the seed)", MindVals.Changed(Fresh(r).Current, seed, 0.0005f).Count == 9);
        Check("Reset sets all nine to the seed", s.Reset(out why) && MindVals.Changed(s.Current, seed, 0.0005f).Count == 0);
        Check("UndoReset takes them off the seed again", s.UndoReset(out why) && MindVals.Changed(s.Current, seed, 0.0005f).Count == 9);
    }

    // D-20 (24 Nov): turning hold on or off is the user's event, saved in the same write as the hold itself
    static void TestHoldEvents()
    {
        string p = PathOf("Eva", "Alex");
        Rig r = new Rig();
        MindStore s = NewLoaded(r, 3, Mine(), false);
        Check("SetHold(true) is accepted", s.SetHold(true));
        Check("exactly one save (the .bak and the main file)", r.Writes == 2 && MainWrites(r, p) == 1 && s.Rev == 4 && s.Hold);
        Check("exactly one new event", s.Doc.Events.Count == 1);
        MindEvent e = Last(s);
        Check("the event is the user's, kind 'hold_on'", e.By == "you" && e.Kind == "hold_on");
        Check("the event text says what hold does", e.Text == "you turned hold on: chat changes to her nine saved values are refused");
        Check("the event is dated", Regex.IsMatch(e.At, @"^2026-11-23T\d\d:\d\d:\d\d$"));
        Check("a fresh load keeps hold and the event together", Fresh(r).Hold && Fresh(r).Doc.Events.Count == 1 && Fresh(r).Doc.Events[0].Kind == "hold_on");
        r.Log.Clear();
        Check("SetHold(true) again: accepted, no write, no event", s.SetHold(true) && r.Writes == 0 && s.Doc.Events.Count == 1 && s.Rev == 4);
        Check("SetHold(false) is accepted", s.SetHold(false) && !s.Hold);
        Check("one more save and one more event", r.Writes == 2 && s.Doc.Events.Count == 2 && s.Rev == 5);
        e = Last(s);
        Check("the event is the user's, kind 'hold_off'", e.By == "you" && e.Kind == "hold_off");
        Check("the hold_off text", e.Text == "you turned hold off: the chat can change her nine saved values again");
        r.Log.Clear();
        Check("SetHold(false) again: accepted, no write, no event", s.SetHold(false) && r.Writes == 0 && s.Doc.Events.Count == 2);
        Check("her values were never touched by the hold events", NearAll(s.Current, Mine()));

        // from Absent: the file is made with the card's values as hers, hold on, and that one event
        r = new Rig();
        s = Fresh(r);
        Check("Absent: SetHold(true) is accepted", s.SetHold(true));
        Check("Absent: one write, the main file", r.Writes == 1 && r.Log[0] == p);
        Check("Absent: the card values are hers, hold is on, there is one event, the user's hold_on",
            NearAll(s.Current, SeedVals()) && s.Hold && s.Doc.Events.Count == 1 && s.Doc.Events[0].By == "you" && s.Doc.Events[0].Kind == "hold_on");
        r = new Rig();
        s = Fresh(r);
        r.Log.Clear();
        Check("Absent: SetHold(false) changes nothing, writes nothing, logs nothing", s.SetHold(false) && r.Writes == 0 && s.State == StoreState.Absent);

        // refused states add no event and write nothing
        r = new Rig();
        s = new MindStore(r.Io());
        Check("NotRequested: SetHold refused, no write", !s.SetHold(true) && r.Writes == 0);

        // 200 of hers and some of yours: the hold event is added and none of yours is dropped
        r = new Rig();
        s = NewLoaded(r, 0, Mine(), false);
        for (int i = 0; i < 5; i++) s.AddEvent(Ev("you", "y" + i));
        for (int i = 0; i < 195; i++) s.AddEvent(Ev("her", "h" + i));
        Check("setup: the log is full (200)", s.Doc.Events.Count == 200);
        Check("SetHold(true) with a full log is accepted", s.SetHold(true));
        Check("the log is still 200 long", s.Doc.Events.Count == 200);
        Check("all of the user's entries are kept and the hold event is the newest", CountBy(s, "you") == 6 && Last(s).Kind == "hold_on");
        Check("the oldest of hers went", CountBy(s, "her") == 194 && s.Doc.Events.Find(delegate(MindEvent x) { return x.By == "her"; }).Text == "h1");

        // with nothing but the user's entries, none is dropped
        r = new Rig();
        s = NewLoaded(r, 0, Mine(), false);
        for (int i = 0; i < 200; i++) s.AddEvent(Ev("you", "y" + i));
        Check("200 of the user's entries and a hold event: all 201 are kept", s.SetHold(true) && s.Doc.Events.Count == 201 && CountBy(s, "you") == 201);
    }

    // ================================================================ plan 01-10 (24 Nov): the "Why did she do that?" box and the saved events
    // D-09 layout, D-10 (the last five, newest first), D-11 (what is saved, whose it is), D-12 (dated saved entries) and D-19 (an event may
    // make the file; a saved event never moves the rev). Every name and request below is invented.
    static string[] Ws(params string[] w) { return w; }

    static void TestMindText()
    {
        // D-09, the two examples the owner chose, character for character (7-space indent, two spaces after the stamp)
        string no = MindText.Entry("19:42", MindText.Decision("bend over", "order", "shy", "no", 0.41f, 0.58f, -0.17f, Ws("put as an order", "respect is low (0.38)"), false, false));
        Check("D-09 example 1 (NO) is exactly the owner's five lines", no ==
            "19:42  \"bend over\" (an order, shy gear)\n" +
            "       -> NO. She was not willing enough:\n" +
            "       willing 0.41 - asks 0.58 = -0.17\n" +
            "       Biggest reasons: put as an order,\n" +
            "       respect is low (0.38)");
        string yes = MindText.Entry("19:40", MindText.Decision("come here", "request", "confident", "yes", 0.52f, 0.30f, 0.22f, Ws(), false, false));
        Check("D-09 example 2 (YES) is exactly the owner's two lines", yes ==
            "19:40  \"come here\" (a request)\n" +
            "       -> YES  (0.52 - 0.30 = +0.22)");

        // the other outcomes follow the interface rules
        Check("reluctant yes", MindText.Decision("sit closer", "request", "shy", "reluctant", 0.31f, 0.28f, 0.03f, Ws(), false, false) ==
            "\"sit closer\" (a request, shy gear)\n-> YES, reluctantly  (0.31 - 0.28 = +0.03)");
        Check("conditional, ordered: she wants to be asked properly", MindText.Decision("kneel", "order", "confident", "conditional", 0.40f, 0.45f, -0.05f, Ws("put as an order"), false, false) ==
            "\"kneel\" (an order)\n-> NOT YET. She wants to be asked properly:\nwilling 0.40 - asks 0.45 = -0.05\nBiggest reasons: put as an order");
        Check("conditional, a shouted order: asked properly too", MindText.Decision("kneel", "shouted order", "confident", "conditional", 0.40f, 0.53f, -0.13f, Ws("put as an order"), false, false).Contains("-> NOT YET. She wants to be asked properly:"));
        Check("conditional, not ordered: she was not ready", MindText.Decision("dance for me", "invitation", "shy", "conditional", 0.38f, 0.45f, -0.07f, Ws("this is a lot to ask"), false, false) ==
            "\"dance for me\" (an invitation, shy gear)\n-> NOT YET. She was not ready:\nwilling 0.38 - asks 0.45 = -0.07\nBiggest reasons: this is a lot to ask");
        Check("a pushed no", MindText.Decision("bend over", "order", "confident", "no", 0.35f, 0.64f, -0.29f, Ws("he pushed after a no", "respect is low (0.38)"), true, false) ==
            "\"bend over\" (an order)\n-> NO. He pushed after a no:\nwilling 0.35 - asks 0.64 = -0.29\nBiggest reasons: he pushed after a no,\nrespect is low (0.38)");
        Check("tier 0 (always fine) has no numbers", MindText.Decision("sit down", "request", "shy", "yes", 0f, 0f, 0f, Ws(), false, true) ==
            "\"sit down\" (a request, shy gear)\n-> YES  (always fine)");
        Check("the shouted-order and invitation words", MindText.Decision("x", "shouted order", "confident", "yes", 0.5f, 0.3f, 0.2f, null, false, false).StartsWith("\"x\" (a shouted order)")
            && MindText.Decision("x", "invitation", "confident", "yes", 0.5f, 0.3f, 0.2f, null, false, false).StartsWith("\"x\" (an invitation)"));
        Check("three reasons: each on its own line, commas between", MindText.Decision("x", "order", "confident", "no", 0.1f, 0.5f, -0.4f, Ws("a", "b", "c"), false, false).EndsWith("Biggest reasons: a,\nb,\nc"));
        Check("a refusal with no reasons has no 'Biggest reasons' line", !MindText.Decision("x", "order", "confident", "no", 0.1f, 0.5f, -0.4f, Ws(), false, false).Contains("Biggest reasons"));
        Check("the signed score: zero is +0.00, a tiny negative too", MindText.Signed(0f) == "+0.00" && MindText.Signed(-0.001f) == "+0.00" && MindText.Signed(0.224f) == "+0.22" && MindText.Signed(-0.166f) == "-0.17");
        Check("a reason with a control character is shown cleaned", MindText.Decision("x", "order", "confident", "no", 0.1f, 0.5f, -0.4f, Ws("a\nb\tc"), false, false).EndsWith("Biggest reasons: a b c"));

        // plan 02-11 (25 Nov, AGN-08, todo 2): a refusal made before the decision because she has disengaged or withdrawn. The wording is a draft
        // for the owner (assumption A16); these cases pin the draft, so a change of wording is one edit in MindText.Refusal and here.
        Check("Refusal, disengage: the request, NO, never weighed, the reason - and no numbers", MindText.Refusal("kneel down", "order", "disengage", Ws("irritation 0.78 (she disengages at 0.65 or more)")) ==
            "\"kneel down\" (an order)\n-> NO. She has disengaged from him, so this was never weighed:\nWhy: irritation 0.78 (she disengages at 0.65 or more)");
        Check("Refusal, withdrawn: her wording, two reasons one per line with a comma between", MindText.Refusal("come closer", "request", "withdrawn", Ws("hurt 0.40 (she withdraws at 0.35 or more)", "comfort 0.30 (she withdraws below 0.35)")) ==
            "\"come closer\" (a request)\n-> NO. She has withdrawn from him, so this was never weighed:\nWhy: hurt 0.40 (she withdraws at 0.35 or more),\ncomfort 0.30 (she withdraws below 0.35)");
        Check("Refusal never shows weighed numbers or a score", !MindText.Refusal("x", "order", "disengage", Ws("a")).Contains("willing") && !MindText.Refusal("x", "order", "disengage", Ws("a")).Contains("asks"));
        Check("Refusal, another stance word: 'She is <word>', cleaned and cut to 20 characters", MindText.Refusal("x", "order", "guarded", null).Contains("-> NO. She is guarded, so this was never weighed:")
            && MindText.Refusal("x", "order", "abcdefghijklmnopqrstuvwxyz", null).Contains("She is abcdefghijklmnopqrst, so"));
        Check("Refusal with no reasons has no Why line", !MindText.Refusal("x", "order", "disengage", Ws()).Contains("Why:") && !MindText.Refusal("x", "order", "disengage", null).Contains("Why:"));
        string longReason = MindText.Refusal("x", "order", "disengage", Ws(new string('r', 81)));
        Check("Refusal: an 81-character reason is cut to 80", longReason.EndsWith("Why: " + new string('r', 80)));
        string dirtyRefusal = MindText.Refusal("bend\nover\u0001 now", "order", "dis\nengage", Ws("a\nb\tc"));
        Check("Refusal: control characters in the request, the stance and a reason become spaces; the lines stay as built", dirtyRefusal ==
            "\"bend over now\" (an order)\n-> NO. She is dis engage, so this was never weighed:\nWhy: a b c");
        Check("Refusal, a null request does not throw", MindText.Refusal(null, "order", "disengage", null).StartsWith("\"\" (an order)"));

        // T-01-28: a request with control characters or over 60 characters is shown cleaned and cut
        string dirty = MindText.Decision("bend\nover\u0001 now\t\"x\"", "order", "confident", "yes", 0.5f, 0.3f, 0.2f, null, false, false);
        Check("control characters in the request become spaces, and there is still exactly one line break after the first line", dirty.Split('\n').Length == 2 && dirty.StartsWith("\"bend over now \"x\"\" (an order)"));
        string longReq = new string('x', 70);
        Check("a request over 60 characters is cut to 60", MindText.Decision(longReq, "request", "confident", "yes", 0.5f, 0.3f, 0.2f, null, false, false).StartsWith("\"" + new string('x', 60) + "\" (a request)"));
        Check("a null request does not throw", MindText.Decision(null, "request", "confident", "yes", 0.5f, 0.3f, 0.2f, null, false, false).StartsWith("\"\" (a request)"));
        Check("CleanReq: spaces collapse, the ends are trimmed", MindText.CleanReq("  a \n\n b  ") == "a b");
        Check("Entry puts 7 spaces before every following line, whatever the stamp", MindText.Entry("3 Dec 09:05", "l1\nl2\nl3") == "3 Dec 09:05  l1\n       l2\n       l3");

        // the stamp: HH:mm for today, 'd MMM HH:mm' for another day, always InvariantCulture
        DateTime now = new DateTime(2026, 12, 3, 22, 30, 0);
        Check("Stamp today is HH:mm", MindText.Stamp(new DateTime(2026, 12, 3, 9, 5, 0), now) == "09:05");
        Check("Stamp another day is 'd MMM HH:mm'", MindText.Stamp(new DateTime(2026, 12, 1, 9, 5, 0), now) == "1 Dec 09:05" && MindText.Stamp(new DateTime(2026, 11, 23, 19, 42, 0), now) == "23 Nov 19:42");
        System.Globalization.CultureInfo keep = System.Threading.Thread.CurrentThread.CurrentCulture;
        try
        {
            System.Threading.Thread.CurrentThread.CurrentCulture = new System.Globalization.CultureInfo("de-DE");
            Check("Stamp ignores the machine's culture (December is Dec, not Dez)", MindText.Stamp(new DateTime(2026, 12, 1, 9, 5, 0), now) == "1 Dec 09:05");
            Check("the numbers ignore a decimal-comma culture", MindText.Decision("x", "request", "confident", "yes", 0.52f, 0.30f, 0.22f, null, false, false).EndsWith("(0.52 - 0.30 = +0.22)"));
        }
        catch (ArgumentException) { Check("de-DE is not available on this Mono (the culture checks could not run)", true); }
        finally { System.Threading.Thread.CurrentThread.CurrentCulture = keep; }
        Check("a stamp that cannot be read shows --:--", MindText.Stamp(DateTime.MinValue, now) == "--:--");
        Check("ParseAt reads the saved time", MindText.ParseAt("2026-11-23T10:00:05") == new DateTime(2026, 11, 23, 10, 0, 5));
        Check("ParseAt of junk is MinValue", MindText.ParseAt("yesterday") == DateTime.MinValue && MindText.ParseAt(null) == DateTime.MinValue && MindText.ParseAt("") == DateTime.MinValue);
    }

    static MindShown Sh(int minute, string body)
    {
        MindShown s = new MindShown();
        s.At = new DateTime(2026, 11, 24, 10, minute, 0); s.Body = body;
        return s;
    }

    static void TestMindBox()
    {
        DateTime now = new DateTime(2026, 11, 24, 12, 0, 0);
        List<MindShown> seven = new List<MindShown>();
        for (int i = 1; i <= 7; i++) seven.Add(Sh(i, "b" + i));
        string ln = "\n" + MindText.BOX_LINE + "\n";
        Check("the line between entries is 30 dashes", MindText.BOX_LINE == new string('-', 30));
        Check("Box shows the last 5, newest first, a line of dashes between", MindText.Box(seven, now, 5) ==
            "10:07  b7" + ln + "10:06  b6" + ln + "10:05  b5" + ln + "10:04  b4" + ln + "10:03  b3");
        Check("Box with fewer than max shows them all", MindText.Box(seven.GetRange(0, 2), now, 5) == "10:02  b2" + ln + "10:01  b1");
        Check("Box of nothing is empty", MindText.Box(new List<MindShown>(), now, 5) == "" && MindText.Box(null, now, 5) == "" && MindText.Box(seven, now, 0) == "");
        List<MindShown> two = new List<MindShown>();
        two.Add(Sh(1, "x")); two.Add(Sh(1, "y"));
        Check("entries with the same time keep their order of arrival, the later one on top", MindText.Box(two, now, 5) == "10:01  y" + ln + "10:01  x");
        List<MindShown> multi = new List<MindShown>();
        multi.Add(Sh(5, "\"a\" (a request)\n-> YES  (0.52 - 0.30 = +0.22)"));
        Check("a multi-line body is indented in the box", MindText.Box(multi, now, 5) == "10:05  \"a\" (a request)\n       -> YES  (0.52 - 0.30 = +0.22)");
        List<MindShown> old = new List<MindShown>();
        MindShown o = new MindShown(); o.At = new DateTime(2026, 11, 20, 19, 42, 0); o.Body = "old";
        old.Add(o);
        Check("a saved entry from an older day carries its date", MindText.Box(old, now, 5) == "20 Nov 19:42  old");

        // merge: two lists that are each in time order, ties keep the older list first
        List<MindShown> a = new List<MindShown>(); a.Add(Sh(0, "a")); a.Add(Sh(5, "c"));
        List<MindShown> b = new List<MindShown>(); b.Add(Sh(2, "b")); b.Add(Sh(5, "d"));
        List<MindShown> m = MindText.Merge(a, b);
        Check("Merge keeps time order and puts the first list first on a tie", m.Count == 4 && m[0].Body == "a" && m[1].Body == "b" && m[2].Body == "c" && m[3].Body == "d");
        Check("Merge with a null side", MindText.Merge(null, b).Count == 2 && MindText.Merge(a, null).Count == 2 && MindText.Merge(null, null).Count == 0);
    }

    static MindEvent EvK(string by, string kind, string text, string at)
    {
        MindEvent e = new MindEvent();
        e.By = by; e.Kind = kind; e.Text = text; e.At = at;
        return e;
    }

    // MUST NOT: a Lab action shown or saved as something Eva did or felt (T-01-29)
    static void TestEventBody()
    {
        Check("the user's Lab entry reads as the user's, unchanged", MindText.EventBody(EvK("you", "lab_set", "you set trust to 0.90 (was 0.62)", "")) == "you set trust to 0.90 (was 0.62)");
        Check("a reset by the user", MindText.EventBody(EvK("you", "reset", "you reset Eva to her card", "")) == "you reset Eva to her card");
        Check("the user's entry whose text does not say 'you' gets 'you: '", MindText.EventBody(EvK("you", "restore", "restored the start of this session", "")) == "you: restored the start of this session");
        Check("the user's entry never reads as a decision of hers", !MindText.EventBody(EvK("you", "lab_set", "-> NO. She was not willing enough:", "")).StartsWith("-> "));
        Check("her offence says what it is", MindText.EventBody(EvK("her", "offence", "rude: trust -0.02, respect -0.03", "")) == "offence - rude: trust -0.02, respect -0.03");
        Check("her saved decision is its stored text", MindText.EventBody(EvK("her", "no", "\"x\" (an order)\n-> NO. She was not willing enough:", "")) == "\"x\" (an order)\n-> NO. She was not willing enough:");
        Check("an entry with an unknown 'by' is not taken for the user's or shown as hers without a mark", MindText.EventBody(EvK("who", "k", "t", "")).StartsWith("?"));
        List<MindEvent> ev = new List<MindEvent>();
        ev.Add(EvK("her", "no", "d1", "2026-11-23T10:00:05"));
        ev.Add(EvK("you", "lab_set", "you set respect to 0.2", "2026-11-23T10:05:00"));
        ev.Add(EvK("her", "offence", "rude: trust -0.02", "garbage"));
        List<MindShown> sh = MindText.FromEvents(ev);
        Check("FromEvents keeps the order, the stored times and marks them saved", sh.Count == 3 && sh[0].Body == "d1" && sh[0].At == new DateTime(2026, 11, 23, 10, 0, 5) && sh[0].Saved && sh[1].Body == "you set respect to 0.2" && sh[2].At == DateTime.MinValue);
        Check("FromEvents of null is empty", MindText.FromEvents(null).Count == 0);
    }

    static MindEvent Saved(string kind, string text)
    {
        MindEvent e = new MindEvent();
        e.By = "her"; e.Kind = kind; e.Text = text;
        return e;
    }

    // D-19 and the owner's rule of 24 Nov: Record saves a saved event at once, may make the file, and never moves the rev
    static void TestRecord()
    {
        string why;
        string p = PathOf("Eva", "Alex");

        // no save yet: the event makes the file, with the card's values as hers
        Rig r = new Rig();
        MindStore s = Fresh(r);
        Check("Absent: setup", s.State == StoreState.Absent && r.Writes == 0);
        Check("Absent: Record of a saved event is accepted", s.Record(Saved("no", "first")));
        Check("Absent: one write, the main file (no .bak yet)", r.Writes == 1 && r.Log[0] == p && !r.Files.ContainsKey(p + ".bak"));
        Check("Absent -> Loaded", s.State == StoreState.Loaded && s.Doc != null);
        Check("Absent: the new file has rev 0", s.Rev == 0 && s.Doc.Rev == 0);
        Check("Absent: the card's values are hers", NearAll(s.Current, SeedVals()));
        Check("Absent: the file carries the seed and its hash", NearAll(s.Doc.Seed, SeedVals()) && s.Doc.SeedHash == MindNames.SeedHash(SeedVals()));
        Check("Absent: one event, hers, dated", s.Doc.Events.Count == 1 && s.Doc.Events[0].By == "her" && s.Doc.Events[0].Kind == "no" && Regex.IsMatch(s.Doc.Events[0].At, @"^2026-11-23T\d\d:\d\d:\d\d$"));
        MindStore again = Fresh(r);
        Check("Absent: a fresh load reads it back (rev 0, one event, not hold)", again.State == StoreState.Loaded && again.Rev == 0 && again.Doc.Events.Count == 1 && !again.Hold && !again.FromBak);
        Check("Absent: the script's first set (rev 0) is still accepted and moves the rev to 1", s.ApplySet(0, Bump(SeedVals(), 0, -0.02f), out why) && why == "ok" && s.Rev == 1);

        // no card values known: an event must not make a file from zeros
        r = new Rig();
        s = new MindStore(r.Io());
        s.Load(DIR, "Eva", "Alex", null);
        Check("Absent without a seed: Record is refused and writes nothing", s.State == StoreState.Absent && !s.Record(Saved("no", "x")) && r.Writes == 0 && s.State == StoreState.Absent);

        // loaded: saved at once, the rev is as it was, the two-slot write holds
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        Check("Loaded: Record is accepted", s.Record(Saved("offence", "rude: trust -0.02")));
        Check("Loaded: the rev is the same before and after", s.Rev == 3 && s.Doc.Rev == 3 && Fresh(r).Rev == 3);
        Check("Loaded: the two-slot write: .bak first, then the main file", r.Writes == 2 && r.Log[0] == p + ".bak" && r.Log[1] == p);
        Check("Loaded: the event is in the file, her values are untouched", Fresh(r).Doc.Events.Count == 1 && NearAll(s.Current, Mine()));
        Check("Loaded: Saved moves forward (the file was written)", Regex.IsMatch(s.Doc.Saved, @"^2026-11-23T\d\d:\d\d:\d\d$") && s.Doc.Saved != "2026-11-22T09:00:00");
        Check("Loaded: the .bak holds the text from before", Parse(r.Files[p + ".bak"]).Events.Count == 0 && Parse(r.Files[p + ".bak"]).Rev == 3);
        Check("Loaded: a second and a third event keep the rev too", s.Record(Saved("conditional", "b")) && s.Record(Saved("pushed", "c")) && s.Rev == 3 && s.Doc.Events.Count == 3);

        // amended 24 Nov: an ApplySet that carries the rev from before the event is still applied
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        Check("amended 24 Nov: Record, then a set with the rev from before the event is applied",
            s.Record(Saved("no", "x")) && s.ApplySet(3, Other(), out why) && why == "ok" && s.Rev == 4 && NearAll(s.Current, Other()));
        Check("amended 24 Nov: ... and the event is still in the file next to the new values", Fresh(r).Doc.Events.Count == 1 && NearAll(Fresh(r).Current, Other()) && Fresh(r).Rev == 4);
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        Check("amended 24 Nov: a set made BEFORE the event and a set made after it both carry rev 3", s.ApplySet(3, Other(), out why) && why == "ok" && s.Rev == 4 && s.Record(Saved("no", "y")) && s.Rev == 4 && s.ApplySet(4, Mine(), out why) && why == "ok" && s.Rev == 5);
        // AddEvent and the Lab actions still move the rev: only Record keeps it
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        Check("AddEvent still moves the rev (the Lab and the store's own users rely on it)", s.AddEvent(Ev("you", "z")) && s.Rev == 4);
        Check("LabSet and SetHold still move the rev", s.LabSet(Other(), "t") && s.Rev == 5 && s.SetHold(true) && s.Rev == 6);

        // D-11: a plain yes is never saved
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        Check("a yes is refused and writes nothing", !s.Record(Saved("yes", "x")) && !s.Record(Saved("reluctant", "x")) && r.Writes == 0 && s.Doc.Events.Count == 0);
        r = new Rig();
        s = Fresh(r);
        Check("Absent: a yes creates no file", !s.Record(Saved("yes", "x")) && r.Writes == 0 && r.Files.Count == 0 && s.State == StoreState.Absent);

        // refused states
        r = new Rig();
        s = new MindStore(r.Io());
        Check("NotRequested: Record returns false and writes nothing", !s.Record(Saved("no", "x")) && r.Writes == 0 && r.Files.Count == 0);
        r = new Rig();
        string good = Format(MakeDoc("Eva", "Alex", 4, SeedVals(), false));
        r.Files[p] = good.Substring(0, good.Length / 3);
        r.Files[p + ".bak"] = good.Substring(0, good.Length / 2);
        s = Fresh(r);
        Check("Unreadable: Record returns false and writes nothing, both files as they were",
            s.State == StoreState.Unreadable && !s.Record(Saved("no", "x")) && r.Writes == 0 && r.Files[p] == good.Substring(0, good.Length / 3) && r.Files[p + ".bak"] == good.Substring(0, good.Length / 2));
        Check("Record(null) is refused", !NewLoaded(new Rig(), 0, Mine(), false).Record(null));

        // hold freezes the nine values, not the log
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), true);
        Check("hold on: Record still works and changes no value", s.Record(Saved("no", "x")) && s.Hold && NearAll(s.Current, Mine()) && s.Doc.Events.Count == 1);

        // the caller's event is copied; a time given is kept
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        MindEvent mine = Saved("no", "x");
        Check("Record copies the event and gives it a time", s.Record(mine) && mine.At == "" && s.Doc.Events[0].At != "");
        MindEvent dated = Saved("no", "y");
        dated.At = "2026-11-20T08:00:00";
        Check("Record keeps a time that was given", s.Record(dated) && s.Doc.Events[1].At == "2026-11-20T08:00:00");

        // the cap: 150 of the user's, then 250 of hers through Record: the oldest of hers go, none of the user's, and the rev stays
        r = new Rig();
        s = NewLoaded(r, 0, Mine(), false);
        for (int i = 0; i < 150; i++) s.AddEvent(Ev("you", "y" + i));
        int rev = s.Rev;
        for (int i = 0; i < 250; i++) s.Record(Saved("no", "h" + i));
        Check("the cap holds for Record: 200 entries, all 150 of the user's kept", s.Doc.Events.Count == 200 && CountBy(s, "you") == 150 && CountBy(s, "her") == 50);
        Check("the newest of hers is kept and the oldest of hers went first", Last(s).Text == "h249" && s.Doc.Events.Find(delegate(MindEvent x) { return x.By == "her"; }).Text == "h200");
        Check("250 saved events did not move the rev", s.Rev == rev);

        // a failed write changes nothing, from Loaded and from Absent
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        r.ArmThrow(1);
        Check("Loaded: a write that fails returns false, the store is as it was", !s.Record(Saved("no", "x")) && s.Doc.Events.Count == 0 && s.Rev == 3 && s.State == StoreState.Loaded);
        r.Disarm();
        Check("Loaded: after the failure the next Record works", s.Record(Saved("no", "x")) && s.Doc.Events.Count == 1 && s.Rev == 3);
        r = new Rig();
        s = Fresh(r);
        r.ArmThrow(1);
        Check("Absent: a write that fails leaves it Absent with no file", !s.Record(Saved("no", "x")) && s.State == StoreState.Absent && s.Doc == null && r.Files.Count == 0);
        // a crash in the middle of the main write: the .bak has the good text
        r = new Rig();
        s = NewLoaded(r, 3, Mine(), false);
        r.ArmTear(2);
        Check("a torn main write: false, and a fresh load returns the old good save from the .bak", !s.Record(Saved("no", "x")) && Fresh(r).State == StoreState.Loaded && Fresh(r).FromBak && Fresh(r).Doc.Events.Count == 0 && Fresh(r).Rev == 3);
    }

    public static int Main()
    {
        TestNames();
        TestVals();
        TestLoad();
        TestRefusals();
        TestFirstWrite();
        TestTwoSlot();
        TestRevGuard();
        TestHold();
        TestLabSet();
        TestEvents();
        TestSession();
        TestRestore();
        TestReset();
        TestUndo();
        TestUnreadableReset();
        TestSeedOnlyByReset();
        TestHoldEvents();
        TestMindText();
        TestMindBox();
        TestEventBody();
        TestRecord();
        Console.WriteLine("store test: " + _pass + " passed, " + _fail + " failed");
        return _fail > 0 ? 1 : 0;
    }
}
