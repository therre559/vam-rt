// VaMRT bisect probe 08 - THROWAWAY. Finds which declaration in VaMRT_Face 0.11.x crashes VaM's built-in compiler
// (23 Nov, 20:02, 20:05 and 20:19: TypeBuilder:CreateType -> mono_class_from_typeref).
// Holds: SYNTHETIC lead, not code from Face: generic types instantiated over an enum and a struct declared in this file (field, static initialiser, method signature, base type, nullable)
// Add it to a Person in the default scene. If it loads, the message log says "VaMRT probe 08 loaded". Delete after the bisect.
using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;
using SimpleJSON;
using UnityEngine;

namespace VaMRT_probe08
{
    public class VaMRT_Probe08 : MVRScript
    {
        Dictionary<P08_State, float> _byState = new Dictionary<P08_State, float>();
        List<P08_Pair> _pairs = new List<P08_Pair>();
        static readonly Dictionary<P08_State, string> LABELS = new Dictionary<P08_State, string> { { P08_State.A, "a" }, { P08_State.B, "b" } };
        List<P08_Pair> Echo(Dictionary<P08_State, P08_Pair> d) { return new List<P08_Pair>(d.Values); }

        public override void Init()
        {
            try
            {
                _byState[P08_State.A] = 1f; _pairs.Add(new P08_Pair()); P08_Bag b = new P08_Bag(); b.Add(P08_State.B);
                if (LABELS.Count != 2 || Echo(new Dictionary<P08_State, P08_Pair>()).Count != 0) SuperController.LogError("VaMRT probe 08: wrong counts");

                SuperController.LogMessage("VaMRT probe 08 loaded");
            }
            catch (Exception e) { SuperController.LogError("VaMRT probe 08: " + e); }
        }
    }

    public enum P08_State { A, B }

    public struct P08_Pair { public P08_State S; public float V; }

    public sealed class P08_Bag : List<P08_State> { public P08_State? Last; public KeyValuePair<P08_State, P08_Pair> Kv; }
}
