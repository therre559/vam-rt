// VaMRT bisect probe 07 - THROWAWAY. Finds which declaration in VaMRT_Face 0.11.x crashes VaM's built-in compiler
// (23 Nov, 20:02, 20:05 and 20:19: TypeBuilder:CreateType -> mono_class_from_typeref).
// Holds: data classes + static class MindJson (the SimpleJSON codec)
// Add it to a Person in the default scene. If it loads, the message log says "VaMRT probe 07 loaded". Delete after the bisect.
using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;
using SimpleJSON;
using UnityEngine;

namespace VaMRT_probe07
{
    public class VaMRT_Probe07 : MVRScript
    {

        public override void Init()
        {
            try
            {

                SuperController.LogMessage("VaMRT probe 07 loaded");
            }
            catch (Exception e) { SuperController.LogError("VaMRT probe 07: " + e); }
        }
    }

    // The nine saved values, 0..1, in protocol order.
    public sealed class P07_MindVals
    {
        public const int Count = 9;
        public static readonly string[] Names = new string[] { "trust", "affection", "respect", "familiarity", "pride", "boldness", "trustfulness", "agreeableness", "forgiveness" };
        public float[] V;

        public P07_MindVals() { V = new float[Count]; }
        public P07_MindVals(float[] v) { V = (v == null) ? new float[Count] : (float[])v.Clone(); }   // length kept as given: Valid() refuses a wrong one

        public P07_MindVals Clone() { return new P07_MindVals(V); }

        // The indexes whose value differs by more than eps (a NaN counts as changed). A missing or wrong-length side changes all.
        public static List<int> Changed(P07_MindVals a, P07_MindVals b, float eps)
        {
            List<int> r = new List<int>();
            bool ok = a != null && b != null && a.V != null && b.V != null && a.V.Length == Count && b.V.Length == Count;
            for (int i = 0; i < Count; i++)
            {
                if (!ok || !(Math.Abs(a.V[i] - b.V[i]) <= eps)) r.Add(i);
            }
            return r;
        }

        public static bool Same(P07_MindVals a, P07_MindVals b, float eps) { return Changed(a, b, eps).Count == 0; }
    }

    // One entry of the saved event log. By is "her" or "you" (D-11: what the owner did in the Lab is marked as hers, never as Eva's).
    public sealed class P07_MindEvent
    {
        public string At = "";
        public string By = "her";
        public string Kind = "";
        public string Text = "";
    }

    // The saved document (schema v1, SKELETON.md). Vals are her values now, Seed the card's values when the file was made.
    public sealed class P07_MindDoc
    {
        public int V = 1;
        public string C = "";
        public string U = "";
        public int Rev = 0;
        public P07_MindVals Vals = new P07_MindVals();
        public bool Hold = false;
        public P07_MindVals Seed = null;
        public string SeedHash = "";
        public List<P07_MindEvent> Events = new List<P07_MindEvent>();
        public string Saved = "";
    }

    // The codec the plugin binds to P07_MindIO (plan 01-06). It needs SimpleJSON, so it sits outside the Unity-free region above and
    // outside what store_test.sh compiles. Numbers are written as InvariantCulture strings with 4 decimals and read back with
    // float.TryParse(..., InvariantCulture): a decimal-comma Windows must not corrupt her values (Pitfall 11).
    // Parse returns null for anything it cannot trust (not JSON, no closing brace, a missing key, a bad number); the store then falls
    // back to the .bak or calls the save Unreadable. Format refuses to hand back text that does not read back to the same values.
    public static class P07_MindJson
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
                string k = P07_MindVals.Names[from + i];
                if (!Has(o, k) || !float.TryParse(o[k].Value, System.Globalization.NumberStyles.Float, Inv, out f)) return false;
                if (float.IsNaN(f) || float.IsInfinity(f)) return false;
                into[from + i] = f;
            }
            return true;
        }

        static JSONClass ObjOf(JSONClass o, string k) { return Has(o, k) ? o[k].AsObject : null; }

        static string StrOf(JSONClass o, string k) { return Has(o, k) ? o[k].Value : ""; }

        static JSONClass ValsToJson(P07_MindVals v, int from, int count)
        {
            JSONClass o = new JSONClass();
            for (int i = 0; i < count; i++) o[P07_MindVals.Names[from + i]] = new JSONData(N4(v.V[from + i]));
            return o;
        }

        // text -> document, or null
        public static P07_MindDoc Parse(string text)
        {
            try
            {
                if (string.IsNullOrEmpty(text)) return null;
                if (!text.TrimEnd().EndsWith("}")) return null;          // a torn write: SimpleJSON would still hand back half an object
                JSONNode root = JSON.Parse(text);
                JSONClass o = (root != null) ? root.AsObject : null;
                if (o == null) return null;
                P07_MindDoc d = new P07_MindDoc();
                int v, rev;
                if (!ReadInt(o, "v", out v) || !ReadInt(o, "rev", out rev)) return null;
                if (!Has(o, "c") || !Has(o, "u") || !Has(o, "hold") || !Has(o, "saved")) return null;
                d.V = v; d.Rev = rev;
                d.C = o["c"].Value; d.U = o["u"].Value;
                string h = o["hold"].Value.ToLower();
                d.Hold = (h == "true" || h == "1");
                d.Saved = o["saved"].Value;
                float[] vals = new float[P07_MindVals.Count];
                if (!ReadVals(ObjOf(o, "rel"), 0, 4, vals) || !ReadVals(ObjOf(o, "per"), 4, 5, vals)) return null;
                d.Vals = new P07_MindVals(vals);
                JSONClass seed = ObjOf(o, "seed");
                if (seed != null)
                {
                    float[] sv = new float[P07_MindVals.Count];
                    if (ReadVals(ObjOf(seed, "rel"), 0, 4, sv) && ReadVals(ObjOf(seed, "per"), 4, 5, sv)) d.Seed = new P07_MindVals(sv);
                }
                d.SeedHash = StrOf(o, "seedHash");
                d.Events = new List<P07_MindEvent>();
                if (Has(o, "events"))
                {
                    JSONArray a = o["events"].AsArray;
                    if (a != null)
                    {
                        for (int i = 0; i < a.Count; i++)
                        {
                            JSONClass e = a[i].AsObject;
                            if (e == null) continue;
                            P07_MindEvent ev = new P07_MindEvent();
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
        public static string Format(P07_MindDoc d)
        {
            try
            {
                if (d == null || d.Vals == null || d.Vals.V == null || d.Vals.V.Length != P07_MindVals.Count) return null;
                JSONClass o = new JSONClass();
                o["v"] = new JSONData(d.V.ToString(Inv));
                o["c"] = new JSONData(d.C);
                o["u"] = new JSONData(d.U);
                o["rev"] = new JSONData(d.Rev.ToString(Inv));
                o["rel"] = ValsToJson(d.Vals, 0, 4);
                o["per"] = ValsToJson(d.Vals, 4, 5);
                o["hold"] = new JSONData(d.Hold ? "true" : "false");
                if (d.Seed != null && d.Seed.V != null && d.Seed.V.Length == P07_MindVals.Count)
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
                P07_MindDoc back = Parse(text);
                if (back == null || back.C != d.C || back.U != d.U || back.Rev != d.Rev || back.Hold != d.Hold) return null;
                if (back.Events.Count != (d.Events == null ? 0 : d.Events.Count)) return null;
                for (int i = 0; i < P07_MindVals.Count; i++) if (Math.Abs(back.Vals.V[i] - d.Vals.V[i]) > 0.00006f) return null;
                return text;
            }
            catch (Exception) { return null; }
        }
    }
}
