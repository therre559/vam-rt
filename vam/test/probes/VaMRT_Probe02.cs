// VaMRT bisect probe 02 - THROWAWAY. Finds which declaration in VaMRT_Face 0.11.x crashes VaM's built-in compiler
// (23 Nov, 20:02, 20:05 and 20:19: TypeBuilder:CreateType -> mono_class_from_typeref).
// Holds: the enum StoreState only
// Add it to a Person in the default scene. If it loads, the message log says "VaMRT probe 02 loaded". Delete after the bisect.
using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;
using SimpleJSON;
using UnityEngine;

namespace VaMRT_probe02
{
    public class VaMRT_Probe02 : MVRScript
    {

        public override void Init()
        {
            try
            {

                SuperController.LogMessage("VaMRT probe 02 loaded");
            }
            catch (Exception e) { SuperController.LogError("VaMRT probe 02: " + e); }
        }
    }

    public enum P02_StoreState { NotRequested, Absent, Loaded, Unreadable }
}
