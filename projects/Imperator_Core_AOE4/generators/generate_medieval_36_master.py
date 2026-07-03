import json

def build_total_war_medieval_36_master():
    print("\n=======================================================")
    print("🏛️  MEDIEVAL 2 TOTAL WAR: COMPILING 36-GENERAL FLEET    ")
    print("=======================================================")
    
    master_ai_matrix = {
        "mod_name": "Imperator_Core_M2TW_36_Immortal_Pantheon",
        "engine_targets": ["Medieval_2_Total_War"],
        "registry": {
            "richard_lionheart":   {"battle_floor": 0.95, "tactical": "HEAVY_KNIGHT_WEDGE_CRUSH"},
            "saladin":             {"battle_floor": 0.35, "tactical": "ARID_SKIRMISH_ATTRITION"},
            "khalid_ibn_al_walid": {"battle_floor": 0.90, "tactical": "CRESCENT_ENCIRCLEMENT"},
            "william_wallace":     {"battle_floor": 0.10, "tactical": "SCHILTRON_ANTI_CAVALRY"},
            "charlemagne":         {"battle_floor": 0.60, "tactical": "SYMMETRICAL_ACIES_LINE"},
            "william_conqueror":   {"battle_floor": 0.70, "tactical": "FEIGNED_RETREAT_ARCHER"},
            "ragnar_lodbrok":      {"battle_floor": 0.85, "tactical": "HIGH_FURY_SHIELD_WALL"},
            "el_cid":              {"battle_floor": 0.50, "tactical": "ADAPTIVE_RESERVE_SHIFT"},
            "joan_of_arc":         {"battle_floor": 0.80, "tactical": "ZEALOUS_MORALE_VANGUARD"},
            "alfred_the_great":    {"battle_floor": 0.20, "tactical": "STATIONARY_STAKE_WALL"},
            "frederick_barbarossa":{"battle_floor": 0.80, "tactical": "IRON_FRONTAL_SLEDGE"},
            "baibars":             {"battle_floor": 0.85, "tactical": "MAMLUK_COUNTER_WEDGE"},
            "edward_longshanks":   {"battle_floor": 0.30, "tactical": "LONGBOW_ZONING_STAKES"},
            "brian_boru":          {"battle_floor": 0.75, "tactical": "GALLOWGLASS_AXE_FLANK"},
            "baldwin_iv":          {"battle_floor": 0.10, "tactical": "UNYIELDING_CENTER_HOLD"},
            "louis_ix":            {"battle_floor": 0.70, "tactical": "CHIVALRIC_LINE_HAMMER"},
            "timur":               {"battle_floor": 0.90, "tactical": "ELEPHANT_FLAME_TERROR"},
            "jeanne_de_clisson":   {"battle_floor": 0.60, "tactical": "MARITIME_BOARDING_LOCK"},
            "justinian_the_great": {"battle_floor": 0.55, "tactical": "CATAPHRACT_SHIELD_VOLLEY"},
            "belisarius":          {"battle_floor": 0.40, "tactical": "ELASTIC_TACTICAL_COUNTER"},
            "henry_v":             {"battle_floor": 0.30, "tactical": "STAKE_FUNNEL_DEFILLADE"},
            "bertrand_du_guesclin":{"battle_floor": 0.25, "tactical": "LOW_RISK_COUNTER_SQUEEZE"},
            "jan_zizka":           {"battle_floor": 0.70, "tactical": "WAGENBURG_GUNPOWDER_WALL"},
            "vlad_the_impaler":    {"battle_floor": 0.80, "tactical": "MORALE_DRAIN_SPIKE_AMBUSH"},
            "jan_iii_sobieski":    {"battle_floor": 0.95, "tactical": "WINGED_HUSSAR_SHOCK_WEDGE"},
            "boleslaw_the_brave":  {"battle_floor": 0.80, "tactical": "SYMMETRICAL_LINE_CRUSH"},
            "ivan_the_terrible":   {"battle_floor": 0.30, "tactical": "STRELTSY_GUNPOWDER_DEFILLADE"},
            "casimir_iii_great":   {"battle_floor": 0.40, "tactical": "CROSSBOW_PAVISE_WALL"},
            "casimir_iv_jagiellon":{"battle_floor": 0.65, "tactical": "MERCENARY_LINE_SEAM_SPLIT"},
            "dmitry_donskoy":      {"battle_floor": 0.85, "tactical": "WOODLAND_REAR_AMBUSH"},
            "alexander_nevsky":    {"battle_floor": 0.15, "tactical": "FRACTURED_ICE_CONTAIN"},
            "ivan_iii_great":      {"battle_floor": 0.50, "tactical": "HANDGUNNER_BOMBARD_BATTERY"},
            "stephen_iii_great":   {"battle_floor": 0.10, "tactical": "HIGHLAND_PASS_CHOKE"},
            "bayezid_i":           {"battle_floor": 0.90, "tactical": "LIGHTNING_FLANK_SHATTER"},
            "murad_ii":            {"battle_floor": 0.65, "tactical": "ROTATING_JANISSARY_VOLLEY"},
            "robert_guiscard":     {"battle_floor": 0.70, "tactical": "LINE_SPLIT_FEIGNED_REDUX"}
        }
    }
    
    output_path = "m2tw_medieval_36_master.json"
    with open(output_path, "w") as f:
        json.dump(master_ai_matrix, f, indent=4)
        
    print(f"[✔] Total War Map-Authentic 36-General Fleet Successfully Compiled!")
    print(f"[-] Roster Status: {len(master_ai_matrix['registry'])} Unique Leaders Saved.")
    print(f"[-] Subscription Horizon: 12 Full Months of Content Locked at 3/Month.")
    print(f"[-] Master Data Payload Saved to: {output_path}")
    print("=======================================================")

if __name__ == "__main__":
    build_total_war_medieval_36_master()
