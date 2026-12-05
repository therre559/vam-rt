// VaMRT bisect probe 09 - THROWAWAY. Finds which declaration in VaMRT_Face 0.11.x crashes VaM's built-in compiler
// (23 Nov, 20:02, 20:05 and 20:19: TypeBuilder:CreateType -> mono_class_from_typeref).
// Holds: all new types AND the plugin class uses them the way Face does (store field, MindIO bound with lambdas, a lambda capturing a loop variable)
// Add it to a Person in the default scene. If it loads, the message log says "VaMRT probe 09 loaded". Delete after the bisect.
using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;
using SimpleJSON;
using UnityEngine;

namespace VaMRT_probe09
{
    public class VaMRT_Probe09 : MVRScript
    {
        P09_MindStore _store;
        P09_MindIO _io;
        P09_StoreState _last = P09_StoreState.NotRequested;
        List<JSONStorableFloat> _sl = new List<JSONStorableFloat>();
        void OnSlider(int k) { _last = (_store != null) ? _store.State : P09_StoreState.NotRequested; }

        public override void Init()
        {
            try
            {
                _io = new P09_MindIO();
                _io.Exists = (string p) => MVR.FileManagementSecure.FileManagerSecure.FileExists(p);
                _io.Read = (string p) => MVR.FileManagementSecure.FileManagerSecure.ReadAllText(p);
                _io.Write = (string p, string t) => { };
                _io.Now = () => DateTime.Now;
                _store = new P09_MindStore(_io);
                for (int i = 0; i < 2; i++) { int k = i; JSONStorableFloat f = new JSONStorableFloat("probe" + k, 0.5f, (float x) => { OnSlider(k); }, 0f, 1f, true, true); _sl.Add(f); }

                SuperController.LogMessage("VaMRT probe 09 loaded");
            }
            catch (Exception e) { SuperController.LogError("VaMRT probe 09: " + e); }
        }
    }

    public enum P09_StoreState { NotRequested, Absent, Loaded, Unreadable }

    // The nine saved values, 0..1, in protocol order.
    public sealed class P09_MindVals
    {
        public const int Count = 9;
        public static readonly string[] Names = new string[] { "trust", "affection", "respect", "familiarity", "pride", "boldness", "trustfulness", "agreeableness", "forgiveness" };
        public float[] V;

        public P09_MindVals() { V = new float[Count]; }
        public P09_MindVals(float[] v) { V = (v == null) ? new float[Count] : (float[])v.Clone(); }   // length kept as given: Valid() refuses a wrong one

        public P09_MindVals Clone() { return new P09_MindVals(V); }

        // The indexes whose value differs by more than eps (a NaN counts as changed). A missing or wrong-length side changes all.
        public static List<int> Changed(P09_MindVals a, P09_MindVals b, float eps)
        {
            List<int> r = new List<int>();
            bool ok = a != null && b != null && a.V != null && b.V != null && a.V.Length == Count && b.V.Length == Count;
            for (int i = 0; i < Count; i++)
            {
                if (!ok || !(Math.Abs(a.V[i] - b.V[i]) <= eps)) r.Add(i);
            }
            return r;
        }

        public static bool Same(P09_MindVals a, P09_MindVals b, float eps) { return Changed(a, b, eps).Count == 0; }
    }

    // One entry of the saved event log. By is "her" or "you" (D-11: what the owner did in the Lab is marked as hers, never as Eva's).
    public sealed class P09_MindEvent
    {
        public string At = "";
        public string By = "her";
        public string Kind = "";
        public string Text = "";
    }

    // The saved document (schema v1, SKELETON.md). Vals are her values now, Seed the card's values when the file was made.
    public sealed class P09_MindDoc
    {
        public int V = 1;
        public string C = "";
        public string U = "";
        public int Rev = 0;
        public P09_MindVals Vals = new P09_MindVals();
        public bool Hold = false;
        public P09_MindVals Seed = null;
        public string SeedHash = "";
        public List<P09_MindEvent> Events = new List<P09_MindEvent>();
        public string Saved = "";
    }

    public delegate bool P09_MindExistsFn(string path);
    public delegate string P09_MindReadFn(string path);
    public delegate void P09_MindWriteFn(string path, string text);
    public delegate P09_MindDoc P09_MindParseFn(string text);
    public delegate string P09_MindFormatFn(P09_MindDoc doc);
    public delegate DateTime P09_MindNowFn();

    public sealed class P09_MindIO
    {
        public P09_MindExistsFn Exists;
        public P09_MindReadFn Read;
        public P09_MindWriteFn Write;
        public P09_MindParseFn Parse;
        public P09_MindFormatFn Format;
        public P09_MindNowFn Now;
    }

    // File names and the seed hash. Sanitising can make two different names alike ("Eva?" and "Eva_"), so the name also carries an
    // 8-hex FNV-1a hash of the RAW pair; the raw names are stored inside the file and checked on load (D-01).
    public static class P09_MindNames
    {
        static string F2(float v) { return v.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture); }

        // Only [A-Za-z0-9_-] survives, every other character becomes '_', runs of '_' collapse, cut to 24 characters, empty becomes "x".
        public static string Sanitize(string s)
        {
            if (s == null) return "x";
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            for (int i = 0; i < s.Length && sb.Length < 24; i++)
            {
                char ch = s[i];
                bool ok = (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || (ch >= '0' && ch <= '9') || ch == '_' || ch == '-';
                char o = ok ? ch : '_';
                if (o == '_' && sb.Length > 0 && sb[sb.Length - 1] == '_') continue;
                sb.Append(o);
            }
            return sb.Length == 0 ? "x" : sb.ToString();
        }

        // FNV-1a, 32 bit, over the UTF-16 characters (offset 2166136261, prime 16777619).
        public static uint Fnv32(string s)
        {
            uint h = 2166136261u;
            if (s != null)
            {
                for (int i = 0; i < s.Length; i++)
                {
                    h ^= (uint)s[i];
                    h = unchecked(h * 16777619u);
                }
            }
            return h;
        }

        public static string Hex8(uint h) { return h.ToString("x8", System.Globalization.CultureInfo.InvariantCulture); }

        // vamrt_mind_<char>_<user>_<h8>.json - safe to join to a folder whatever the chat sends.
        public static string FileName(string c, string u)
        {
            string raw = (c == null ? "" : c) + "|" + (u == null ? "" : u);
            return "vamrt_mind_" + Sanitize(c) + "_" + Sanitize(u) + "_" + Hex8(Fnv32(raw)) + ".json";
        }

        // 'trust=0.75,affection=0.70,...' with 2-decimal invariant numbers: the text the seed hash is taken over.
        public static string SeedText(P09_MindVals v)
        {
            if (v == null || v.V == null) return "";
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            for (int i = 0; i < P09_MindVals.Count && i < v.V.Length; i++)
            {
                if (i > 0) sb.Append(",");
                sb.Append(P09_MindVals.Names[i]).Append("=").Append(F2(v.V[i]));
            }
            return sb.ToString();
        }

        public static string SeedHash(P09_MindVals v) { return Hex8(Fnv32(SeedText(v))); }
    }

    // The store: one per plugin. State says what a caller may do; only Loaded and Absent accept changes.
    public sealed class P09_MindStore
    {
        public P09_StoreState State = P09_StoreState.NotRequested;
        public P09_MindDoc Doc = null;            // the last valid document (null while Absent, NotRequested or Unreadable)
        public string Path = "";              // the main file; the second slot is Path + ".bak"
        public P09_MindVals Seed = new P09_MindVals();
        public string LastError = "";
        public bool FromBak = false;          // true when the document came from the .bak because the main file did not validate
        public string C = "";
        public string U = "";

        readonly P09_MindIO _io;
        string _lastGood = null;              // the text of the last document known to be valid on disk: goes into the .bak on the next write

        public P09_MindStore(P09_MindIO io) { _io = io; }

        // Her values now: the document's when Loaded, the card's seed when Absent (no save yet). Null when NotRequested or
        // Unreadable: the values are unknown, and the seed there would pass for hers.
        public P09_MindVals Current
        {
            get
            {
                if (State == P09_StoreState.Loaded && Doc != null) return Doc.Vals;
                if (State == P09_StoreState.Absent) return Seed;
                return null;
            }
        }

        public int Rev { get { return Doc != null ? Doc.Rev : 0; } }

        static string Join(string dir, string name)
        {
            if (string.IsNullOrEmpty(dir)) return name;
            char last = dir[dir.Length - 1];
            return (last == '/' || last == '\\') ? dir + name : dir + "/" + name;
        }

        // A document is trusted only if: version 1, the key inside is the pair asked for, rev >= 0, nine finite values in 0..1.
        public static bool Valid(P09_MindDoc d, string c, string u)
        {
            if (d == null || d.V != 1 || d.Rev < 0) return false;
            if (d.C != c || d.U != u) return false;
            return ValuesOk(d.Vals);
        }

        // Nine finite values in 0..1 (used for a loaded document and for every set the store is asked to take).
        static bool ValuesOk(P09_MindVals v)
        {
            if (v == null || v.V == null || v.V.Length != P09_MindVals.Count) return false;
            for (int i = 0; i < P09_MindVals.Count; i++)
            {
                float x = v.V[i];
                if (float.IsNaN(x) || float.IsInfinity(x) || x < 0f || x > 1f) return false;
            }
            return true;
        }

        // null = there is no file; "" = there is one that could not be read (it must never look like "no save yet")
        string ReadOne(string path)
        {
            try
            {
                if (!_io.Exists(path)) return null;
                string t = _io.Read(path);
                return t == null ? "" : t;
            }
            catch (Exception e)    // VaM may be reading the file right now: unknown is not absent, so it can never lead to a write
            {
                LastError = "cannot read " + path + ": " + e.Message;
                return "";
            }
        }

        P09_MindDoc ParseValid(string text, string c, string u)
        {
            if (string.IsNullOrEmpty(text)) return null;
            P09_MindDoc d = null;
            try { d = _io.Parse(text); }
            catch (Exception e) { LastError = "cannot parse: " + e.Message; d = null; }     // a torn file is expected, not an error to raise
            if (!Valid(d, c, u)) return null;
            if (d.Events == null) d.Events = new List<P09_MindEvent>();
            return d;
        }

        // Reads the save for this pair. Never writes, however it goes. True when the store can take changes (Loaded or Absent).
        public bool Load(string dir, string c, string u, P09_MindVals seed)
        {
            C = c; U = u;
            Seed = (seed != null) ? seed.Clone() : new P09_MindVals();
            Path = Join(dir, P09_MindNames.FileName(c, u));
            Doc = null; _lastGood = null; FromBak = false; LastError = "";
            State = P09_StoreState.Unreadable;           // until proven otherwise: nothing below may leave a state that writes

            string main = ReadOne(Path);
            string bak = ReadOne(Path + ".bak");
            if (main == null && bak == null) { State = P09_StoreState.Absent; return true; }   // nothing to lose; the file is made on the first real change

            P09_MindDoc d = ParseValid(main, c, u);
            if (d != null)
            {
                Doc = d; _lastGood = main; State = P09_StoreState.Loaded;
                return true;
            }
            string mainNote = (main == null) ? "no main file" : "main file not valid";
            d = ParseValid(bak, c, u);
            if (d != null)
            {
                Doc = d; _lastGood = bak; FromBak = true; State = P09_StoreState.Loaded;
                LastError = mainNote + ", loaded from the .bak";
                return true;
            }
            LastError = "neither the main file nor the .bak is a valid save for this pair (" + mainNote + ")";
            return false;                            // Unreadable: never written over
        }

        // ---------------------------------------------------------------------------------------------- the write side (task 2)
        // Every change below works on a copy (Draft) and replaces Doc only after both files were written, so a failed write leaves
        // the store and the disk as they were. Only Loaded and Absent accept changes; nothing here ever writes while NotRequested
        // or Unreadable. This region only returns false and the reason: pushing a fresh block after a refusal is the plugin's job.

        public const int EventCap = 200;      // past this the oldest of HER entries go first; the user's are never dropped (D-11)
        public const float Eps = 0.0005f;     // a value counts as changed only when it moves by more than this

        public bool Hold { get { return Doc != null && Doc.Hold; } }

        bool CanChange() { return State == P09_StoreState.Loaded || State == P09_StoreState.Absent; }

        string Stamp()
        {
            DateTime t = (_io.Now != null) ? _io.Now() : DateTime.Now;
            return t.ToString("yyyy-MM-dd'T'HH:mm:ss", System.Globalization.CultureInfo.InvariantCulture);
        }

        static P09_MindDoc CopyDoc(P09_MindDoc d)
        {
            P09_MindDoc n = new P09_MindDoc();
            n.V = d.V; n.C = d.C; n.U = d.U; n.Rev = d.Rev;
            n.Vals = d.Vals.Clone();
            n.Hold = d.Hold;
            n.Seed = (d.Seed != null) ? d.Seed.Clone() : null;
            n.SeedHash = d.SeedHash;
            n.Saved = d.Saved;
            n.Events = new List<P09_MindEvent>();
            if (d.Events != null)
            {
                for (int i = 0; i < d.Events.Count; i++) n.Events.Add(CopyEvent(d.Events[i]));
            }
            return n;
        }

        static P09_MindEvent CopyEvent(P09_MindEvent e)
        {
            P09_MindEvent n = new P09_MindEvent();
            n.At = e.At; n.By = e.By; n.Kind = e.Kind; n.Text = e.Text;
            return n;
        }

        // A copy to change. With no document yet (Absent) it is a new one made from the card's seed: the file is born carrying the
        // seed and its hash, and the values are the seed's until the change puts hers in (D-00c).
        P09_MindDoc Draft()
        {
            if (Doc != null) return CopyDoc(Doc);
            P09_MindDoc d = new P09_MindDoc();
            d.V = 1; d.C = C; d.U = U; d.Rev = 0;
            d.Vals = Seed.Clone();
            d.Hold = false;
            d.Seed = Seed.Clone();
            d.SeedHash = P09_MindNames.SeedHash(Seed);
            d.Events = new List<P09_MindEvent>();
            return d;
        }

        static void AddTo(List<P09_MindEvent> events, P09_MindEvent e)
        {
            events.Add(e);
            while (events.Count > EventCap)
            {
                int drop = -1;
                for (int i = 0; i < events.Count; i++)
                {
                    if (events[i].By != "you") { drop = i; break; }
                }
                if (drop < 0) break;           // nothing but the user's entries is left: keep them all
                events.RemoveAt(drop);
            }
        }

        // The two-slot write: the last good text into the .bak first, then the new text into the main file, so a crash between the
        // two leaves one valid copy. The first write of a new save has no .bak to make. True when both writes went through.
        bool Save(P09_MindDoc next)
        {
            if (!CanChange()) return false;
            try
            {
                next.Rev = next.Rev + 1;
                next.Saved = Stamp();
                string text = _io.Format(next);
                if (string.IsNullOrEmpty(text)) { LastError = "the codec produced no text; nothing written"; return false; }
                if (_lastGood != null) _io.Write(Path + ".bak", _lastGood);
                _io.Write(Path, text);
                _lastGood = text;
            }
            catch (Exception e)    // a full disk or a file VaM holds open: the old save stays as it was, the caller is told
            {
                LastError = "write failed: " + e.Message;
                return false;
            }
            Doc = next; State = P09_StoreState.Loaded; FromBak = false; LastError = "";
            return true;
        }

        // The store part of the script's set: accepted only when Loaded or Absent ("state"), the rev it carries is the file's rev
        // % 100 ("rev"), the nine values are valid ("values"), and hold is off or nothing would change ("hold"). A set that moves no
        // value by more than Eps is accepted and writes nothing ("same"). Otherwise it is applied and saved ("ok", or "io" when the
        // write failed and nothing changed).
        public bool ApplySet(int rev100, P09_MindVals v, out string why)
        {
            why = "state";
            if (!CanChange()) return false;
            if (rev100 != Rev % 100) { why = "rev"; return false; }
            if (!ValuesOk(v)) { why = "values"; return false; }
            if (P09_MindVals.Same(Current, v, Eps)) { why = "same"; return true; }
            if (Hold) { why = "hold"; return false; }
            P09_MindDoc next = Draft();
            next.Vals = v.Clone();
            if (!Save(next)) { why = "io"; return false; }
            why = "ok";
            return true;
        }

        // The user's slider set in the Lab. Applied even with hold on (D-07: hold freezes the nine values against the chat, the
        // sliders still work), logged as an event BY THE USER, never as something she did or felt (D-11), and it bumps the rev so a
        // script set made before it is refused. A set that changes nothing writes nothing and adds no event.
        public bool LabSet(P09_MindVals v, string text)
        {
            if (!CanChange() || !ValuesOk(v)) return false;
            if (P09_MindVals.Same(Current, v, Eps)) return true;
            P09_MindDoc next = Draft();
            next.Vals = v.Clone();
            P09_MindEvent e = new P09_MindEvent();
            e.At = Stamp(); e.By = "you"; e.Kind = "lab_set"; e.Text = (text == null) ? "" : text;
            AddTo(next.Events, e);
            return Save(next);
        }

        // Hold on or off. A change saves once; turning it to the value it already has changes and writes nothing.
        public bool SetHold(bool on)
        {
            if (!CanChange()) return false;
            if (Hold == on) return true;
            P09_MindDoc next = Draft();
            next.Hold = on;
            return Save(next);
        }

        // Adds one entry to the saved event log (with the cap above) and saves. The entry is copied; an empty At gets the time.
        public bool AddEvent(P09_MindEvent e)
        {
            if (e == null || !CanChange()) return false;
            P09_MindDoc next = Draft();
            P09_MindEvent n = CopyEvent(e);
            if (string.IsNullOrEmpty(n.At)) n.At = Stamp();
            AddTo(next.Events, n);
            return Save(next);
        }
    }

    // The codec the plugin binds to P09_MindIO (plan 01-06). It needs SimpleJSON, so it sits outside the Unity-free region above and
    // outside what store_test.sh compiles. Numbers are written as InvariantCulture strings with 4 decimals and read back with
    // float.TryParse(..., InvariantCulture): a decimal-comma Windows must not corrupt her values (Pitfall 11).
    // Parse returns null for anything it cannot trust (not JSON, no closing brace, a missing key, a bad number); the store then falls
    // back to the .bak or calls the save Unreadable. Format refuses to hand back text that does not read back to the same values.
    public static class P09_MindJson
    {
        static readonly System.Globalization.CultureInfo Inv = System.Globalization.CultureInfo.InvariantCulture;
        static string N4(float v) { return v.ToString("0.0000", Inv); }

        static bool Has(JSONClass o, string k) { return o != null && o.HasKey(k); }

        static bool ReadInt(JSONClass o, string k, out int i)
        {
            i = 0;
            return Has(o, k) && int.TryParse(o[k].Value, System.Globalization.NumberStyles.Integer, Inv, out i);
        }

        static bool ReadVals(JSONClass o, int from, int count, float[] into)
        {
            if (o == null) return false;
            for (int i = 0; i < count; i++)
            {
                float f;
                string k = P09_MindVals.Names[from + i];
                if (!Has(o, k) || !float.TryParse(o[k].Value, System.Globalization.NumberStyles.Float, Inv, out f)) return false;
                if (float.IsNaN(f) || float.IsInfinity(f)) return false;
                into[from + i] = f;
            }
            return true;
        }

        static JSONClass ObjOf(JSONClass o, string k) { return Has(o, k) ? o[k].AsObject : null; }

        static string StrOf(JSONClass o, string k) { return Has(o, k) ? o[k].Value : ""; }

        static JSONClass ValsToJson(P09_MindVals v, int from, int count)
        {
            JSONClass o = new JSONClass();
            for (int i = 0; i < count; i++) o[P09_MindVals.Names[from + i]] = new JSONData(N4(v.V[from + i]));
            return o;
        }

        // text -> document, or null
        public static P09_MindDoc Parse(string text)
        {
            try
            {
                if (string.IsNullOrEmpty(text)) return null;
                if (!text.TrimEnd().EndsWith("}")) return null;          // a torn write: SimpleJSON would still hand back half an object
                JSONNode root = JSON.Parse(text);
                JSONClass o = (root != null) ? root.AsObject : null;
                if (o == null) return null;
                P09_MindDoc d = new P09_MindDoc();
                int v, rev;
                if (!ReadInt(o, "v", out v) || !ReadInt(o, "rev", out rev)) return null;
                if (!Has(o, "c") || !Has(o, "u") || !Has(o, "hold") || !Has(o, "saved")) return null;
                d.V = v; d.Rev = rev;
                d.C = o["c"].Value; d.U = o["u"].Value;
                string h = o["hold"].Value.ToLower();
                d.Hold = (h == "true" || h == "1");
                d.Saved = o["saved"].Value;
                float[] vals = new float[P09_MindVals.Count];
                if (!ReadVals(ObjOf(o, "rel"), 0, 4, vals) || !ReadVals(ObjOf(o, "per"), 4, 5, vals)) return null;
                d.Vals = new P09_MindVals(vals);
                JSONClass seed = ObjOf(o, "seed");
                if (seed != null)
                {
                    float[] sv = new float[P09_MindVals.Count];
                    if (ReadVals(ObjOf(seed, "rel"), 0, 4, sv) && ReadVals(ObjOf(seed, "per"), 4, 5, sv)) d.Seed = new P09_MindVals(sv);
                }
                d.SeedHash = StrOf(o, "seedHash");
                d.Events = new List<P09_MindEvent>();
                if (Has(o, "events"))
                {
                    JSONArray a = o["events"].AsArray;
                    if (a != null)
                    {
                        for (int i = 0; i < a.Count; i++)
                        {
                            JSONClass e = a[i].AsObject;
                            if (e == null) continue;
                            P09_MindEvent ev = new P09_MindEvent();
                            ev.At = StrOf(e, "at"); ev.By = StrOf(e, "by"); ev.Kind = StrOf(e, "kind"); ev.Text = StrOf(e, "text");
                            d.Events.Add(ev);
                        }
                    }
                }
                return d;
            }
            catch (Exception) { return null; }       // anything unreadable is "not a save": the store tries the .bak
        }

        // document -> text (readable, one key per line), or null when the text would not read back to the same values
        public static string Format(P09_MindDoc d)
        {
            try
            {
                if (d == null || d.Vals == null || d.Vals.V == null || d.Vals.V.Length != P09_MindVals.Count) return null;
                JSONClass o = new JSONClass();
                o["v"] = new JSONData(d.V.ToString(Inv));
                o["c"] = new JSONData(d.C);
                o["u"] = new JSONData(d.U);
                o["rev"] = new JSONData(d.Rev.ToString(Inv));
                o["rel"] = ValsToJson(d.Vals, 0, 4);
                o["per"] = ValsToJson(d.Vals, 4, 5);
                o["hold"] = new JSONData(d.Hold ? "true" : "false");
                if (d.Seed != null && d.Seed.V != null && d.Seed.V.Length == P09_MindVals.Count)
                {
                    JSONClass s = new JSONClass();
                    s["rel"] = ValsToJson(d.Seed, 0, 4);
                    s["per"] = ValsToJson(d.Seed, 4, 5);
                    o["seed"] = s;
                }
                o["seedHash"] = new JSONData(d.SeedHash == null ? "" : d.SeedHash);
                JSONArray ev = new JSONArray();
                if (d.Events != null)
                {
                    for (int i = 0; i < d.Events.Count; i++)
                    {
                        JSONClass e = new JSONClass();
                        e["at"] = new JSONData(d.Events[i].At == null ? "" : d.Events[i].At);
                        e["by"] = new JSONData(d.Events[i].By == null ? "" : d.Events[i].By);
                        e["kind"] = new JSONData(d.Events[i].Kind == null ? "" : d.Events[i].Kind);
                        e["text"] = new JSONData(d.Events[i].Text == null ? "" : d.Events[i].Text);
                        ev.Add(e);
                    }
                }
                o["events"] = ev;
                o["saved"] = new JSONData(d.Saved == null ? "" : d.Saved);
                string text = o.ToString("  ");
                // the guard: a codec bug must never put an unreadable file on disk (the store treats null as "nothing written")
                P09_MindDoc back = Parse(text);
                if (back == null || back.C != d.C || back.U != d.U || back.Rev != d.Rev || back.Hold != d.Hold) return null;
                if (back.Events.Count != (d.Events == null ? 0 : d.Events.Count)) return null;
                for (int i = 0; i < P09_MindVals.Count; i++) if (Math.Abs(back.Vals.V[i] - d.Vals.V[i]) > 0.00006f) return null;
                return text;
            }
            catch (Exception) { return null; }
        }
    }
}
