using UnrealBuildTool;
using System.Collections.Generic;

public class Project_GladiatorEditorTarget : TargetRules
{
    public Project_GladiatorEditorTarget(TargetInfo Target) : base(Target)
    {
        Type = TargetType.Editor;
        DefaultBuildSettings = BuildSettingsVersion.Latest;
        IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
        ExtraModuleNames.Add("Project_Gladiator");
    }
}
