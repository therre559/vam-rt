// VaMRT bisect probe 05 - THROWAWAY. Finds which declaration in VaMRT_Face 0.11.x crashes VaM's built-in compiler
// (23 Nov, 20:02, 20:05 and 20:19: TypeBuilder:CreateType -> mono_class_from_typeref).
// Holds: data classes + static class MindNames
// Add it to a Person in the default scene. If it loads, the message log says "VaMRT probe 05 loaded". Delete after the bisect.
using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;
using SimpleJSON;
using UnityEngine;

namespace VaMRT_probe05
{
    public class VaMRT_Probe05 : MVRScript
    {

        public override void Init()
        {
            try
            {

                SuperController.LogMessage("VaMRT probe 05 loaded");
            }
            catch (Exception e) { SuperController.LogError("VaMRT probe 05: " + e); }
        }
    }

    // The nine saved values, 0..1, in protocol order.
    public sealed class P05_MindVals
    {
        public const int Count = 9;
        public static readonly string[] Names = new string[] { "trust", "affection", "respect", "familiarity", "pride", "boldness", "trustfulness", "agreeableness", "forgiveness" };
        public float[] V;

        public P05_MindVals() { V = new float[Count]; }
        public P05_MindVals(float[] v) { V = (v == null) ? new float[Count] : (float[])v.Clone(); }   // length kept as given: Valid() refuses a wrong one

        public P05_MindVals Clone() { return new P05_MindVals(V); }

        // The indexes whose value differs by more than eps (a NaN counts as changed). A missing or wrong-length side changes all.
        public static List<int> Changed(P05_MindVals a, P05_MindVals b, float eps)
        {
            List<int> r = new List<int>();
            bool ok = a != null && b != null && a.V != null && b.V != null && a.V.Length == Count && b.V.Length == Count;
            for (int i = 0; i < Count; i++)
            {
                if (!ok || !(Math.Abs(a.V[i] - b.V[i]) <= eps)) r.Add(i);
            }
            return r;
        }

        public static bool Same(P05_MindVals a, P05_MindVals b, float eps) { return Changed(a, b, eps).Count == 0; }
    }

    // One entry of the saved event log. By is "her" or "you" (D-11: what the owner did in the Lab is marked as hers, never as Eva's).
    public sealed class P05_MindEvent
    {
        public string At = "";
        public string By = "her";
        public string Kind = "";
        public string Text = "";
    }

    // The saved document (schema v1, SKELETON.md). Vals are her values now, Seed the card's values when the file was made.
    public sealed class P05_MindDoc
    {
        public int V = 1;
        public string C = "";
        public string U = "";
        public int Rev = 0;
        public P05_MindVals Vals = new P05_MindVals();
        public bool Hold = false;
        public P05_MindVals Seed = null;
        public string SeedHash = "";
        public List<P05_MindEvent> Events = new List<P05_MindEvent>();
        public string Saved = "";
    }

    // File names and the seed hash. Sanitising can make two different names alike ("Eva?" and "Eva_"), so the name also carries an
    // 8-hex FNV-1a hash of the RAW pair; the raw names are stored inside the file and checked on load (D-01).
    public static class P05_MindNames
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
        public static string SeedText(P05_MindVals v)
        {
            if (v == null || v.V == null) return "";
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            for (int i = 0; i < P05_MindVals.Count && i < v.V.Length; i++)
            {
                if (i > 0) sb.Append(",");
                sb.Append(P05_MindVals.Names[i]).Append("=").Append(F2(v.V[i]));
            }
            return sb.ToString();
        }

        public static string SeedHash(P05_MindVals v) { return Hex8(Fnv32(SeedText(v))); }
    }
}
