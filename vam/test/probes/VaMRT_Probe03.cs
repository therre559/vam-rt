// VaMRT bisect probe 03 - THROWAWAY. Finds which declaration in VaMRT_Face 0.11.x crashes VaM's built-in compiler
// (23 Nov, 20:02, 20:05 and 20:19: TypeBuilder:CreateType -> mono_class_from_typeref).
// Holds: the three data classes MindVals, MindEvent, MindDoc
// Add it to a Person in the default scene. If it loads, the message log says "VaMRT probe 03 loaded". Delete after the bisect.
using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;
using SimpleJSON;
using UnityEngine;

namespace VaMRT_probe03
{
    public class VaMRT_Probe03 : MVRScript
    {

        public override void Init()
        {
            try
            {

                SuperController.LogMessage("VaMRT probe 03 loaded");
            }
            catch (Exception e) { SuperController.LogError("VaMRT probe 03: " + e); }
        }
    }

    // The nine saved values, 0..1, in protocol order.
    public sealed class P03_MindVals
    {
        public const int Count = 9;
        public static readonly string[] Names = new string[] { "trust", "affection", "respect", "familiarity", "pride", "boldness", "trustfulness", "agreeableness", "forgiveness" };
        public float[] V;

        public P03_MindVals() { V = new float[Count]; }
        public P03_MindVals(float[] v) { V = (v == null) ? new float[Count] : (float[])v.Clone(); }   // length kept as given: Valid() refuses a wrong one

        public P03_MindVals Clone() { return new P03_MindVals(V); }

        // The indexes whose value differs by more than eps (a NaN counts as changed). A missing or wrong-length side changes all.
        public static List<int> Changed(P03_MindVals a, P03_MindVals b, float eps)
        {
            List<int> r = new List<int>();
            bool ok = a != null && b != null && a.V != null && b.V != null && a.V.Length == Count && b.V.Length == Count;
            for (int i = 0; i < Count; i++)
            {
                if (!ok || !(Math.Abs(a.V[i] - b.V[i]) <= eps)) r.Add(i);
            }
            return r;
        }

        public static bool Same(P03_MindVals a, P03_MindVals b, float eps) { return Changed(a, b, eps).Count == 0; }
    }

    // One entry of the saved event log. By is "her" or "you" (D-11: what the owner did in the Lab is marked as hers, never as Eva's).
    public sealed class P03_MindEvent
    {
        public string At = "";
        public string By = "her";
        public string Kind = "";
        public string Text = "";
    }

    // The saved document (schema v1, SKELETON.md). Vals are her values now, Seed the card's values when the file was made.
    public sealed class P03_MindDoc
    {
        public int V = 1;
        public string C = "";
        public string U = "";
        public int Rev = 0;
        public P03_MindVals Vals = new P03_MindVals();
        public bool Hold = false;
        public P03_MindVals Seed = null;
        public string SeedHash = "";
        public List<P03_MindEvent> Events = new List<P03_MindEvent>();
        public string Saved = "";
    }
}
