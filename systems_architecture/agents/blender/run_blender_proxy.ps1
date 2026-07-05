$ErrorActionPreference = "Stop"

$env:TBB_MALLOC_DISABLE_REPLACEMENT="1"

$Root = "C:\Users\giggl\OneDrive\Documents\GitHub\Imperator_AAA_Engine_Core"
$Blender = "C:\Program Files\Blender Foundation\Blender 5.1\blender.exe"
$Script = "$Root\systems_architecture\agents\blender\proxy_scene_builder.py"
$Receipt = "$Root\projects\Project_Gladiator\generated_receipts\gladiator_1137_receipt.json"

& $Blender --background --python $Script -- $Receipt
