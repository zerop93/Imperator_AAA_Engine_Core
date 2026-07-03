import json

def build_total_war_classical_36_master():
    print("\n=======================================================")
    print("🏛️  ROME TOTAL WAR 2: COMPILING ULTIMATE 36-MASTER FLEET")
    print("=======================================================")
    
    master_ai_matrix = {
        "mod_name": "Imperator_Core_TW2_36_Classical_Immortal_Pantheon",
        "engine_targets": ["Rome_Total_War_2"],
        "registry": {
            "alexander_the_great":  {"battle_floor": 0.85, "tactical": "CAVALRY_WEDGE_SHOCK"},
            "scipio_africanus":     {"battle_floor": 0.45, "tactical": "ADAPTIVE_RESERVE_FLANK_BOX"},
            "julius_caesar":        {"battle_floor": 0.65, "tactical": "ACIES_TRIPLEX_RESERVE"},
            "hannibal_barca":       {"battle_floor": 0.30, "tactical": "CONCAVE_RETREAT_ENVELOPE"},
            "trajan":               {"battle_floor": 0.55, "tactical": "COMBINED_ARMS_SHIELD_WALL"},
            "xerxes":               {"battle_floor": 0.90, "tactical": "CONTINUOUS_MASS_SWARM"},
            "cleopatra":            {"battle_floor": 0.25, "tactical": "MORALE_DRAIN_FEINT"},
            "philip_the_great":     {"battle_floor": 0.75, "tactical": "INTERLOCKING_SARISSA_ANVIL"},
            "miltiades":            {"battle_floor": 0.70, "tactical": "DOUBLE_FLANK_SQUEEZE"},
            "themistocles":         {"battle_floor": 0.60, "tactical": "CHOKE_LANE_NAVAL_RAM"},
            "leonidas":             {"battle_floor": 0.10, "tactical": "SHIELD_WALL_PASS_LOCK"},
            "joshua":               {"battle_floor": 0.80, "tactical": "PSYCHOLOGICAL_PANIC_BREACH"},
            "pyrrhus_of_epirus":    {"battle_floor": 0.75, "tactical": "ELEPHANT_LINE_BREACH"},
            "epaminondas":          {"battle_floor": 0.50, "tactical": "OBLIQUE_LOADED_WING_SWEEP"},
            "achilles":             {"battle_floor": 0.95, "tactical": "HEROIC_LEADER_SNIP_WEDGE"},
            "hector":               {"battle_floor": 0.10, "tactical": "BULWARK_SHIELD_WALL_LOCK"},
            "mark_antony":          {"battle_floor": 0.85, "tactical": "FRONTAL_LINE_CRUSH"},
            "marcus_aurelius":      {"battle_floor": 0.30, "tactical": "ELASTIC_DEFENSE_CONTAIN"},
            "brennus":              {"battle_floor": 0.90, "tactical": "FURIOUS_CELTIC_WEDGE"},
            "theologian_pirates":   {"battle_floor": 0.60, "tactical": "MARITIME_BOARDING_LOCK"},
            "jugurtha":             {"battle_floor": 0.40, "tactical": "DESERT_FEIGNED_RETREAT"},
            "maharbal":             {"battle_floor": 0.85, "tactical": "INSTANT_REAR_SHATTER"},
            "alaric_i":             {"battle_floor": 0.75, "tactical": "GOTH_LINE_SMASH"},
            "gaiseric":             {"battle_floor": 0.65, "tactical": "VANDAL_BEACH_LANDING"},
            "totila":               {"battle_floor": 0.35, "tactical": "FABIAN_BOW_GRIND"},
            "spartacus":            {"battle_floor": 0.90, "tactical": "GLADIATOR_FLANK_AMBUSH"},
            "attila_the_hun":       {"battle_floor": 0.90, "tactical": "NOMADIC_CANTABRIAN_SWARM"},
            "vercingetorix":        {"battle_floor": 0.80, "tactical": "SCORCHED_EARTH_AMBUSH"},
            "arminius":             {"battle_floor": 0.85, "tactical": "EXTENDED_COLUMN_STRIKE"},
            "mithridates_vi":       {"battle_floor": 0.80, "tactical": "CHARIOT_SCYTHE_SWEEP"},
            "surena":               {"battle_floor": 0.70, "tactical": "NOMADIC_CANTABRIAN_LOOP"},
            "shapur_i":             {"battle_floor": 0.85, "tactical": "CATAPHRACT_IRON_SLEDGE"},
            "seleucus_i":           {"battle_floor": 0.75, "tactical": "ELEPHANT_PHALANX_GRID"},
            "hamilcar_barca":       {"battle_floor": 0.30, "tactical": "MOUNTAIN_EDGE_HARASS"},
            "syphax":               {"battle_floor": 0.75, "tactical": "CRESCENT_REAR_SHATTER"},
            "zenobia":              {"battle_floor": 0.45, "tactical": "ELASTIC_COUNTER_FLANK"}
        }
    }
    
    output_path = "tw2_classical_36_master.json"
    with open(output_path, "w") as f:
        json.dump(master_ai_matrix, f, indent=4)
        
    print(f"[✔] Total War Map-Authentic 36-Classical Fleet Successfully Compiled!")
    print(f"[-] Roster Status: {len(master_ai_matrix['registry'])} Unique Leaders Saved.")
    print(f"[-] Subscription Horizon: 12 Full Months of Content Locked at 3/Month.")
    print(f"[-] Master Data Payload Saved to: {output_path}")
    print("=======================================================")

if __name__ == "__main__":
    build_total_war_classical_36_master()
