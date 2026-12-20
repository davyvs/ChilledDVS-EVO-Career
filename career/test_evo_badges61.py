"""EVO Career 6.1 badges (2026-12-20, the owner "we need way more badges"): the 22 new badge metrics of
release61/badges61.json "new_metrics" in evo_career.py (ACH_METRICS, ach_value + rp_badge), checked with the 6.1b badge
list = the 69 live badges + the 41 new ones (BADGES below = the achievements list of release61/career_config.61b.json):
  * all 110 rows are valid badges (none dropped); a row with an unknown metric is still ignored;
  * each new metric awards its badge at the entry that reaches the target: medals, daily contracts, weekly challenges,
    club races, crews (founded, joined, and let in by the entry test between two entries), roleplay jobs / deliveries /
    taxi rides / convoys / 5-star rides / night fares / money earned, map %, cars driven, refuels, driving course,
    fines (received: applied + voided by an EVO event, 2026-12-20 6.1 r3 D8a), busted, busts;
  * the roleplay badges count what the fold kept whatever the roleplay switches say now (a switch takes no badge back);
  * 2026-12-20 (6.1 r3, D8b): the police-record badges (fines, busted) never show with a driver's name in the public
    export (badge_latest, the badge count, the recent list); the driver's own export keeps them;
  * deterministic (entry order, repeated entries) and never lost or paid twice while the ledger grows;
  * the 69 old badges unchanged: a config without the 41 new rows earns the same old badges at the same moments, apart
    from rank badges that the new badges' XP brings forward (or adds), and the money differs by exactly the badges;
  * the public export carries no Steam ID, private key or roleplay key.
Steam IDs below are made up. Run: python -B test_evo_badges61.py [-v]"""
import copy
import importlib.util
import json
import os
import random
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ec = _load("evo_career_badges61", os.path.join(HERE, "evo_career.py"))
RELEASE = os.path.join(os.path.dirname(HERE), "release61")
A, B, C, D = ("7656119" + str(8200000000 + i) for i in range(1, 5))
NAMES = {A: "Anna", B: "Bert", C: "Cleo", D: "Dirk"}
STEAM = re.compile(r"7656119\d{10}")
HAVE_CELLS = os.path.exists(os.path.join(HERE, "eifel_cells.json"))
NEW_METRICS = ("medals_bronze", "medals_silver", "medals_gold", "contracts", "weekly", "club_races", "club_wins", "crew",
               "jobs", "deliveries", "convoys", "taxi_rides", "busts", "map_pct", "five_star", "night_fares", "rp_earned",
               "rp_cars", "refuels", "courses", "fines", "busted")

# the achievements list of release61/career_config.61b.json (make_config61b.py: live 69 + badges61.json's 41, sorted)
BADGES = json.loads(r'''
[
    {"id": "finishes_10", "name": "Getting the Hang", "desc": "Finish 10 runs", "group": "Routes", "metric": "finishes", "target": 10, "money": 1000, "xp": 10},
    {"id": "finishes_50", "name": "Mileage", "desc": "Finish 50 runs", "group": "Routes", "metric": "finishes", "target": 50, "money": 3000, "xp": 30},
    {"id": "finishes_100", "name": "Centurion", "desc": "Finish 100 runs", "group": "Routes", "metric": "finishes", "target": 100, "money": 6000, "xp": 60},
    {"id": "finishes_250", "name": "Eifel Veteran", "desc": "Finish 250 runs", "group": "Routes", "metric": "finishes", "target": 250, "money": 12000, "xp": 100},
    {"id": "finishes_500", "name": "Iron Driver", "desc": "Finish 500 runs", "group": "Routes", "metric": "finishes", "target": 500, "money": 20000, "xp": 150, "hidden": true},
    {"id": "first_route", "name": "First Finish", "desc": "Finish any free-roam route", "group": "Routes", "metric": "routes", "target": 1, "money": 500, "xp": 10},
    {"id": "routes_3", "name": "Sightseer", "desc": "Finish 3 different routes", "group": "Routes", "metric": "routes", "target": 3, "money": 1000, "xp": 15},
    {"id": "routes_5", "name": "Explorer", "desc": "Finish 5 different routes", "group": "Routes", "metric": "routes", "target": 5, "money": 2000, "xp": 25},
    {"id": "routes_10", "name": "Route Collector", "desc": "Finish 10 different routes", "group": "Routes", "metric": "routes", "target": 10, "money": 5000, "xp": 50},
    {"id": "routes_15", "name": "Nearly There", "desc": "Finish 15 different routes", "group": "Routes", "metric": "routes", "target": 15, "money": 7500, "xp": 75},
    {"id": "routes_all", "name": "Every Corner", "desc": "Finish every free-roam route on the map", "group": "Routes", "metric": "routes", "target": "all", "money": 15000, "xp": 100},
    {"id": "pbs_1", "name": "Faster Than Yesterday", "desc": "Set your first personal best", "group": "Speed", "metric": "pbs", "target": 1, "money": 250, "xp": 5},
    {"id": "pbs_10", "name": "Chasing Tenths", "desc": "Beat your own best time 10 times", "group": "Speed", "metric": "pbs", "target": 10, "money": 1500, "xp": 20},
    {"id": "pbs_25", "name": "Tenth Hunter", "desc": "Set 25 personal bests", "group": "Speed", "metric": "pbs", "target": 25, "money": 3000, "xp": 30},
    {"id": "pbs_50", "name": "Obsessed", "desc": "Set 50 personal bests", "group": "Speed", "metric": "pbs", "target": 50, "money": 6000, "xp": 50},
    {"id": "pbs_100", "name": "Data Driven", "desc": "Set 100 personal bests", "group": "Speed", "metric": "pbs", "target": 100, "money": 12000, "xp": 80, "hidden": true},
    {"id": "record_1", "name": "Record Breaker", "desc": "Take a route record from another driver", "group": "Speed", "metric": "records", "target": 1, "money": 2000, "xp": 25},
    {"id": "records_3", "name": "Hat Trick", "desc": "Take 3 route records", "group": "Speed", "metric": "records", "target": 3, "money": 3500, "xp": 35},
    {"id": "records_10", "name": "Record Machine", "desc": "Take 10 route records", "group": "Speed", "metric": "records", "target": 10, "money": 10000, "xp": 80},
    {"id": "records_held_1", "name": "On Top", "desc": "Hold a route record", "group": "Speed", "metric": "records_held", "target": 1, "money": 1500, "xp": 15},
    {"id": "records_held_3", "name": "King of the Eifel", "desc": "Hold the record on 3 routes at the same time (routes with 2 or more drivers)", "group": "Speed", "metric": "records_held", "target": 3, "money": 5000, "xp": 50},
    {"id": "records_held_5", "name": "Eifel Royalty", "desc": "Hold 5 route records at once", "group": "Speed", "metric": "records_held", "target": 5, "money": 8000, "xp": 70},
    {"id": "records_held_10", "name": "Untouchable", "desc": "Hold 10 route records at once", "group": "Speed", "metric": "records_held", "target": 10, "money": 15000, "xp": 100, "hidden": true},
    {"id": "medal_bronze_1", "name": "Bronze Age", "desc": "Earn a bronze medal", "group": "Medals", "metric": "medals_bronze", "target": 1, "money": 500, "xp": 10},
    {"id": "medal_bronze_10", "name": "Podium Collector", "desc": "Bronze or better on 10 routes", "group": "Medals", "metric": "medals_bronze", "target": 10, "money": 4000, "xp": 40},
    {"id": "medal_gold_1", "name": "Golden Touch", "desc": "Earn a gold medal", "group": "Medals", "metric": "medals_gold", "target": 1, "money": 2500, "xp": 25},
    {"id": "medal_gold_5", "name": "Gold Rush", "desc": "Gold on 5 routes", "group": "Medals", "metric": "medals_gold", "target": 5, "money": 7500, "xp": 60},
    {"id": "medal_gold_17", "name": "Midas", "desc": "Gold on every route", "group": "Medals", "metric": "medals_gold", "target": 17, "money": 20000, "xp": 150, "hidden": true},
    {"id": "medal_silver_1", "name": "Silver Lining", "desc": "Earn a silver medal", "group": "Medals", "metric": "medals_silver", "target": 1, "money": 1000, "xp": 15},
    {"id": "race_finish_1", "name": "Lights Out", "desc": "Finish a race against another player", "group": "Racing", "metric": "race_finishes", "target": 1, "money": 500, "xp": 10},
    {"id": "race_finish_10", "name": "Grid Regular", "desc": "Finish 10 races", "group": "Racing", "metric": "race_finishes", "target": 10, "money": 2000, "xp": 20},
    {"id": "race_finish_50", "name": "Wheel to Wheel", "desc": "Finish 50 races", "group": "Racing", "metric": "race_finishes", "target": 50, "money": 8000, "xp": 60},
    {"id": "race_beat_3", "name": "Beat the Pack", "desc": "Win a race with 3 or more drivers behind you", "group": "Racing", "metric": "win_vs", "target": 3, "money": 2500, "xp": 25, "hidden": true},
    {"id": "race_beat_10", "name": "Pack Hunter", "desc": "Beat 10 drivers in races", "group": "Racing", "metric": "win_vs", "target": 10, "money": 3000, "xp": 30},
    {"id": "race_beat_50", "name": "Giant Killer", "desc": "Beat 50 drivers in races", "group": "Racing", "metric": "win_vs", "target": 50, "money": 10000, "xp": 75},
    {"id": "race_win_1", "name": "First Win", "desc": "Win a race against other players", "group": "Racing", "metric": "wins", "target": 1, "money": 1000, "xp": 20},
    {"id": "race_win_3", "name": "Three Times", "desc": "Win 3 races", "group": "Racing", "metric": "wins", "target": 3, "money": 2000, "xp": 25},
    {"id": "race_win_10", "name": "Ten Wins", "desc": "Win 10 races against other players", "group": "Racing", "metric": "wins", "target": 10, "money": 5000, "xp": 50},
    {"id": "race_win_25", "name": "Silverware", "desc": "Win 25 races", "group": "Racing", "metric": "wins", "target": 25, "money": 10000, "xp": 80},
    {"id": "race_win_50", "name": "Sprint King", "desc": "Win 50 races", "group": "Racing", "metric": "wins", "target": 50, "money": 20000, "xp": 120, "hidden": true},
    {"id": "club_race_1", "name": "Members Only", "desc": "Enter a club race", "group": "Club", "metric": "club_races", "target": 1, "money": 500, "xp": 10},
    {"id": "club_win_1", "name": "Club Champion", "desc": "Win a club race", "group": "Club", "metric": "club_wins", "target": 1, "money": 2000, "xp": 20},
    {"id": "club_win_10", "name": "Clubhouse Legend", "desc": "Win 10 club races", "group": "Club", "metric": "club_wins", "target": 10, "money": 8000, "xp": 60},
    {"id": "drag_1", "name": "Off the Line", "desc": "Win a drag duel in the drift & drag app", "group": "Drag", "metric": "drag_wins", "target": 1, "money": 500, "xp": 5},
    {"id": "drag_5", "name": "Launch Control", "desc": "Win 5 drag duels", "group": "Drag", "metric": "drag_wins", "target": 5, "money": 1000, "xp": 10},
    {"id": "drag_10", "name": "Quarter Mile Club", "desc": "Win 10 drag duels", "group": "Drag", "metric": "drag_wins", "target": 10, "money": 2000, "xp": 15},
    {"id": "drag_25", "name": "Strip Regular", "desc": "Win 25 drag duels", "group": "Drag", "metric": "drag_wins", "target": 25, "money": 3000, "xp": 25},
    {"id": "drag_50", "name": "Strip Legend", "desc": "Win 50 drag duels", "group": "Drag", "metric": "drag_wins", "target": 50, "money": 7500, "xp": 50},
    {"id": "drag_100", "name": "Tree Master", "desc": "Win 100 drag duels", "group": "Drag", "metric": "drag_wins", "target": 100, "money": 15000, "xp": 80, "hidden": true},
    {"id": "bet_won_1", "name": "Called It", "desc": "Win a race bet", "group": "Bets", "metric": "bets_won", "target": 1, "money": 1000, "xp": 0},
    {"id": "bet_won_5", "name": "High Roller", "desc": "Win 5 race bets", "group": "Bets", "metric": "bets_won", "target": 5, "money": 3000, "xp": 0, "hidden": true},
    {"id": "bet_won_10", "name": "Bookmaker's Nightmare", "desc": "Win 10 bets", "group": "Bets", "metric": "bets_won", "target": 10, "money": 5000, "xp": 0, "hidden": true},
    {"id": "contracts_1", "name": "On the Clock", "desc": "Finish a daily contract", "group": "Contracts", "metric": "contracts", "target": 1, "money": 300, "xp": 5},
    {"id": "contracts_25", "name": "Reliable", "desc": "Finish 25 daily contracts", "group": "Contracts", "metric": "contracts", "target": 25, "money": 3000, "xp": 30},
    {"id": "contracts_100", "name": "Contractor", "desc": "Finish 100 daily contracts", "group": "Contracts", "metric": "contracts", "target": 100, "money": 10000, "xp": 80},
    {"id": "weekly_1", "name": "Weekly Warrior", "desc": "Finish a weekly challenge", "group": "Contracts", "metric": "weekly", "target": 1, "money": 1000, "xp": 10},
    {"id": "weekly_10", "name": "Every Monday", "desc": "Finish 10 weekly challenges", "group": "Contracts", "metric": "weekly", "target": 10, "money": 6000, "xp": 50},
    {"id": "convoy_1", "name": "Convoy!", "desc": "Finish a convoy job", "group": "Jobs", "metric": "convoys", "target": 1, "money": 500, "xp": 10},
    {"id": "convoy_10", "name": "Road Train", "desc": "Finish 10 convoy jobs", "group": "Jobs", "metric": "convoys", "target": 10, "money": 3000, "xp": 30},
    {"id": "delivery_10", "name": "Parcel Pro", "desc": "Finish 10 deliveries", "group": "Jobs", "metric": "deliveries", "target": 10, "money": 1500, "xp": 15},
    {"id": "delivery_50", "name": "Last Mile", "desc": "Finish 50 deliveries", "group": "Jobs", "metric": "deliveries", "target": 50, "money": 5000, "xp": 40},
    {"id": "job_1", "name": "First Shift", "desc": "Finish a roleplay job", "group": "Jobs", "metric": "jobs", "target": 1, "money": 250, "xp": 5},
    {"id": "job_25", "name": "Working Week", "desc": "Finish 25 jobs", "group": "Jobs", "metric": "jobs", "target": 25, "money": 2500, "xp": 25},
    {"id": "job_100", "name": "Workhorse", "desc": "Finish 100 jobs", "group": "Jobs", "metric": "jobs", "target": 100, "money": 8000, "xp": 60},
    {"id": "job_500", "name": "Eifel Logistics", "desc": "Finish 500 jobs", "group": "Jobs", "metric": "jobs", "target": 500, "money": 20000, "xp": 120, "hidden": true},
    {"id": "earned_100k", "name": "Six Figures", "desc": "Earn 100,000 from jobs", "group": "Jobs", "metric": "rp_earned", "target": 100000, "money": 5000, "xp": 40, "hidden": true},
    {"id": "five_star_10", "name": "Five Star Service", "desc": "10 taxi rides rated 5 stars", "group": "Taxi", "metric": "five_star", "target": 10, "money": 3000, "xp": 30},
    {"id": "night_fare_10", "name": "Night Owl", "desc": "Finish 10 night fares", "group": "Taxi", "metric": "night_fares", "target": 10, "money": 2000, "xp": 20},
    {"id": "taxi_10", "name": "Cabbie", "desc": "Finish 10 taxi rides", "group": "Taxi", "metric": "taxi_rides", "target": 10, "money": 1500, "xp": 15},
    {"id": "taxi_50", "name": "Meter Running", "desc": "Finish 50 taxi rides", "group": "Taxi", "metric": "taxi_rides", "target": 50, "money": 5000, "xp": 40},
    {"id": "map_2", "name": "Out and About", "desc": "Drive 2% of the Eifel roads", "group": "Explorer", "metric": "map_pct", "target": 2, "money": 500, "xp": 5},
    {"id": "map_5", "name": "Local Knowledge", "desc": "Drive 5% of the Eifel roads", "group": "Explorer", "metric": "map_pct", "target": 5, "money": 1500, "xp": 15},
    {"id": "map_10", "name": "Cartographer", "desc": "Drive 10% of the Eifel roads", "group": "Explorer", "metric": "map_pct", "target": 10, "money": 4000, "xp": 35},
    {"id": "map_15", "name": "No Satnav Needed", "desc": "Drive 15% of the Eifel roads", "group": "Explorer", "metric": "map_pct", "target": 15, "money": 8000, "xp": 60, "hidden": true},
    {"id": "rp_cars_5", "name": "Test Driver", "desc": "Drive 5 different cars with the app on", "group": "Explorer", "metric": "rp_cars", "target": 5, "money": 1000, "xp": 10},
    {"id": "busted_1", "name": "Caught Red-Handed", "desc": "Get busted by the police", "group": "Road life", "metric": "busted", "target": 1, "money": 0, "xp": 0, "hidden": true},
    {"id": "course_1", "name": "Back to School", "desc": "Pass the driving course", "group": "Road life", "metric": "courses", "target": 1, "money": 0, "xp": 10, "hidden": true},
    {"id": "fines_10", "name": "Speed Demon", "desc": "Collect 10 speed camera fines", "group": "Road life", "metric": "fines", "target": 10, "money": 0, "xp": 0, "hidden": true},
    {"id": "refuel_1", "name": "Fill Her Up", "desc": "Refuel at a petrol station", "group": "Road life", "metric": "refuels", "target": 1, "money": 200, "xp": 5},
    {"id": "refuel_25", "name": "Loyalty Card", "desc": "Refuel 25 times", "group": "Road life", "metric": "refuels", "target": 25, "money": 1500, "xp": 15},
    {"id": "bust_1", "name": "Long Arm of the Law", "desc": "Make a police bust", "group": "Police", "metric": "busts", "target": 1, "money": 1000, "xp": 10},
    {"id": "bust_10", "name": "Highway Patrol", "desc": "Make 10 police busts", "group": "Police", "metric": "busts", "target": 10, "money": 4000, "xp": 40},
    {"id": "bust_50", "name": "Eifel Sheriff", "desc": "Make 50 police busts", "group": "Police", "metric": "busts", "target": 50, "money": 12000, "xp": 90, "hidden": true},
    {"id": "crew_1", "name": "Squad Up", "desc": "Join or start a crew", "group": "Crew", "metric": "crew", "target": 1, "money": 500, "xp": 10},
    {"id": "garage_1", "name": "Keys in Hand", "desc": "Get your first car (the free starter car counts)", "group": "Garage", "metric": "cars", "target": 1, "money": 500, "xp": 0},
    {"id": "garage_2", "name": "Second Set of Keys", "desc": "Own 2 cars", "group": "Garage", "metric": "cars", "target": 2, "money": 750, "xp": 0},
    {"id": "garage_5", "name": "Collector", "desc": "Have 5 cars in your garage at the same time", "group": "Garage", "metric": "cars", "target": 5, "money": 5000, "xp": 0},
    {"id": "garage_10", "name": "Car Park", "desc": "Own 10 cars", "group": "Garage", "metric": "cars", "target": 10, "money": 10000, "xp": 0},
    {"id": "garage_15", "name": "Museum", "desc": "Own 15 cars", "group": "Garage", "metric": "cars", "target": 15, "money": 15000, "xp": 0, "hidden": true},
    {"id": "garage_25", "name": "Dealer's Best Friend", "desc": "Own 25 cars", "group": "Garage", "metric": "cars", "target": 25, "money": 25000, "xp": 0, "hidden": true},
    {"id": "classes_3", "name": "Mixed Garage", "desc": "Own cars of 3 different classes", "group": "Garage", "metric": "classes", "target": 3, "money": 3000, "xp": 0},
    {"id": "garage_classes", "name": "Full Spectrum", "desc": "Have a car of every class in your garage at the same time", "group": "Garage", "metric": "classes", "target": "all", "money": 10000, "xp": 0, "hidden": true},
    {"id": "plate_1", "name": "Personalised", "desc": "Put your own number plate on", "group": "Garage", "metric": "plate", "target": 1, "money": 500, "xp": 5},
    {"id": "title_1", "name": "Dressed Up", "desc": "Buy a title", "group": "Garage", "metric": "titles", "target": 1, "money": 500, "xp": 5},
    {"id": "titles_5", "name": "Title Collector", "desc": "Own 5 titles", "group": "Garage", "metric": "titles", "target": 5, "money": 3000, "xp": 20},
    {"id": "rank_weekend", "name": "Rank: Weekend Driver", "desc": "Reach the rank Weekend Driver", "group": "Ranks", "metric": "rank", "target": "Weekend Driver", "money": 500, "xp": 0},
    {"id": "rank_local", "name": "Rank: Local", "desc": "Reach the rank Local", "group": "Ranks", "metric": "rank", "target": "Local", "money": 1000, "xp": 0},
    {"id": "rank_regular", "name": "Rank: Ring Regular", "desc": "Reach the rank Ring Regular", "group": "Ranks", "metric": "rank", "target": "Ring Regular", "money": 2500, "xp": 0},
    {"id": "rank_club", "name": "Rank: Club Racer", "desc": "Reach the rank Club Racer", "group": "Ranks", "metric": "rank", "target": "Club Racer", "money": 5000, "xp": 0},
    {"id": "rank_hero", "name": "Rank: Eifel Hero", "desc": "Reach the rank Eifel Hero", "group": "Ranks", "metric": "rank", "target": "Eifel Hero", "money": 10000, "xp": 0},
    {"id": "rank_legend", "name": "Rank: Ring Legend", "desc": "Reach the rank Ring Legend", "group": "Ranks", "metric": "rank", "target": "Ring Legend", "money": 20000, "xp": 0},
    {"id": "days_3", "name": "Coming Back", "desc": "Drive on the Eifel server on 3 different days", "group": "Loyalty", "metric": "days", "target": 3, "money": 1000, "xp": 10},
    {"id": "days_7", "name": "Regular", "desc": "Drive on the Eifel server on 7 different days", "group": "Loyalty", "metric": "days", "target": 7, "money": 2500, "xp": 25},
    {"id": "days_14", "name": "Two Weeks In", "desc": "Drive on 14 different days", "group": "Loyalty", "metric": "days", "target": 14, "money": 4000, "xp": 40},
    {"id": "days_30", "name": "Eifel Resident", "desc": "Drive on the Eifel server on 30 different days", "group": "Loyalty", "metric": "days", "target": 30, "money": 10000, "xp": 75},
    {"id": "days_60", "name": "Part of the Furniture", "desc": "Drive on 60 different days", "group": "Loyalty", "metric": "days", "target": 60, "money": 15000, "xp": 100},
    {"id": "days_100", "name": "Eifel Lifer", "desc": "Drive on 100 different days", "group": "Loyalty", "metric": "days", "target": 100, "money": 20000, "xp": 150, "hidden": true},
    {"id": "clean_3", "name": "Behaving", "desc": "3 days in a row without a DNF", "group": "Loyalty", "metric": "streak_clean", "target": 3, "money": 1000, "xp": 10},
    {"id": "clean_week", "name": "Clean Week", "desc": "Drive 7 days in a row without a DNF in a race", "group": "Loyalty", "metric": "streak_clean", "target": 7, "money": 5000, "xp": 50, "hidden": true},
    {"id": "clean_30", "name": "Saint of the Eifel", "desc": "30 days in a row without a DNF", "group": "Loyalty", "metric": "streak_clean", "target": 30, "money": 15000, "xp": 100, "hidden": true}
]
''')
OLD = [b for b in BADGES if b["metric"] not in NEW_METRICS]                 # the 69 live badges
NEW = [b for b in BADGES if b["metric"] in NEW_METRICS]                     # the 41 of 6.1
BY_ID = {b["id"]: b for b in BADGES}
RANK_IDS = {b["id"] for b in OLD if b["metric"] == "rank"}
RP_METRICS = ("jobs", "deliveries", "convoys", "taxi_rides", "busts", "map_pct", "five_star", "night_fares", "rp_earned",
              "rp_cars", "refuels", "courses", "fines", "busted")
RP_IDS = {b["id"] for b in NEW if b["metric"] in RP_METRICS}
_PROPOSED = os.path.join(HERE, "PROPOSED_ROLEPLAY.json")


def cfg(badges=None, **over):
    """The career config with `badges` (default: all 110) and `over` merged one level deep (merged_config)."""
    return ec.merged_config(dict({"achievements": {"enabled": True, "list": copy.deepcopy(BADGES if badges is None else badges)}},
                                 **over))


_SEQ = [0]


def run(sid, ts, aid="1111", ms=100000, kind="TIMEATTACK"):
    return {"sig": f"{ts}|{sid}|{ms}|{aid}", "type": "run", "ts": ts, "kind": kind, "aid": aid, "sid": sid,
            "driver": NAMES[sid], "ms": ms}


def race(ts, rows, aid="9999", start=None):
    """rows: [(sid, "finished" | "dnf")] in finishing order; start: lights out (club entries need a race START)."""
    e = {"sig": f"{start or ts}|R|{aid}", "type": "race", "ts": ts, "kind": "RACE", "aid": aid,
         "players": [{"sid": s, "driver": NAMES[s], "pos": i + 1, "status": st} for i, (s, st) in enumerate(rows)]}
    if start:
        e["start"] = start
    return e


def led(sid, ts, typ, **kw):
    """A ledger entry as check_action writes it (every amount already decided)."""
    _SEQ[0] += 1
    return dict({"sig": f"web|{typ}|{sid}|{ts}|{_SEQ[0]}", "ts": ts, "seq": _SEQ[0], "sid": sid, "type": typ}, **kw)


def job(sid, ts, jid, kind="delivery", pay=1000, title=None, stars=None, group=None):
    e = led(sid, ts, "rp_job", job_id=jid, kind=kind, pay=pay, base=pay, day=ts[:10], secs=300, km=2.1, route_km=2.0,
            title=title or ("Taxi: Adenau to Wimbach" if kind == "taxi" else "Parcels: Adenau to Wimbach"), stars=stars)
    if group:
        e["group"] = group
    return e


def comp(entries, c, at="2026-12-28 12:00:00", trace=None):
    return ec.compute(entries, c, now=ec._epoch(at), trace=trace)


def badges(r, sid):
    return dict(r["people"][sid]["ach"]) if sid in r["people"] else {}


def start(ts="2026-12-20 09:00:00"):
    """One finished run each (a career and a name): Anna on route 1001, Bert 1002, Cleo 1003, Dirk 1004."""
    return [run(s, ts, aid=str(1000 + n), ms=100000 + n) for n, s in enumerate(NAMES, 1)]


def at(day, minute):
    return f"{day} {minute // 60:02d}:{minute % 60:02d}:00"


# three routes known before 2026-12-20 (as in test_evo_career_part3 / part4): 1111 Anna 60.000 / Bert 65.000,
# 2222 Anna 90.500, SPRINT 3333 Anna 100 / Bert 140 / Cleo 150 s
HIST = [run(A, "2026-12-19 10:00:00", "1111", 60000), run(B, "2026-12-19 10:01:00", "1111", 65000),
        run(A, "2026-12-19 10:02:00", "2222", 90500), run(A, "2026-12-19 10:03:00", "3333", 100000, "SPRINT"),
        run(B, "2026-12-19 10:04:00", "3333", 140000, "SPRINT"), run(C, "2026-12-19 10:05:00", "3333", 150000, "SPRINT")]
CREW = "c0ffee0001"
MEDALS = {"enabled": True, "routes": {"1111": {"gold": 60000, "silver": 65000, "bronze": 70000}}}


def rp_entries():
    """Roleplay ledger entries the fold applies (amounts as check_action stored them): Anna 10 deliveries, a convoy job,
    5 cars, Bert 11 taxi rides (10 night fares, 10 with 5 stars) and 25 refuels, Cleo 26 jobs in one day (the 26th
    over the daily cap of 25: no pay) and the driving course, Dirk 20 jobs of 5,000 and 11 speed camera fines (the 5th
    inside an EVO event: void), Anna busts Bert, Cleo and Dirk 10 times over two days."""
    e = []
    for i in range(10):
        e.append(job(A, at("2026-12-21", 480 + 10 * i), f"a-{i}"))
    e.append(job(A, at("2026-12-21", 600), "a-convoy", kind="convoy", title="Convoy: Adenau to Wimbach", group="AB12"))
    e.append(led(A, at("2026-12-21", 610), "rp_cars", cars=["Car 1", "Car 2", "Car 3", "Car 4"]))
    e.append(led(A, at("2026-12-21", 611), "rp_cars", cars=["Car 4", "Car 5"]))
    for i in range(11):
        e.append(job(B, at("2026-12-22", 1200 + 10 * i), f"b-{i}", kind="taxi", stars=4 if i == 3 else 5,
                     title="Night fare: Adenau to Wimbach" if i < 10 else "Taxi: Adenau to Wimbach"))
    for i in range(25):
        e.append(led(B, at("2026-12-22", 600 + i), "rp_fuel", litres=30.0, cost=57))
    for i in range(26):
        e.append(job(C, at("2026-12-21", 700 + i), f"c-{i}", pay=0 if i == 25 else 1000))   # as check_action stores it
    e.append(led(C, at("2026-12-21", 800), "rp_course", fee=500))
    for i in range(20):
        e.append(job(D, at("2026-12-21", 900 + 10 * i), f"d-{i}", pay=5000))
    for i in range(11):
        e.append(led(D, at("2026-12-22", 300 + 5 * i), "rp_fine", cam_id=f"cam{i}", kind="fixed", speed=80, limit=50,
                     money=100, points=0))
    e.append({"sig": "act|d|1", "type": "activity", "ts": at("2026-12-22", 319), "end": at("2026-12-22", 321), "sid": D,
              "driver": "Dirk", "kind": "TIMEATTACK", "aid": "1111"})       # the 5th fine (05:20) is inside an event
    for n, (day, tgt) in enumerate([("2026-12-23", s) for s in (B, B, C, C, D, D)] + [("2026-12-24", s) for s in (B, B, C, C)]):
        e.append(led(A, at(day, 600 + 10 * n), "rp_bust", target=tgt, target_pk=ec.private_key(tgt), stars=1, fine=500,
                     officer_pay=250, points=0))
    return e


def map_entries():
    counted = sorted(ec.rp_counted(ec.merged_config({})))
    return [led(A, at("2026-12-21", 620), "rp_cells", cells=counted[:94] + ["999:999"]),      # 94 / 4703 = 1.99 %: 1
            led(A, at("2026-12-21", 621), "rp_cells", cells=counted[94:95])]                 # 95 = 2.02 %: 2


def rp_cfg(badges=None):
    return cfg(badges)                  # roleplay itself stays off (DEFAULTS): the fold applies the entries anyway


# ------------------------------------------------------------------------------------------------ the 110 rows
class DefsTest(unittest.TestCase):
    def test_all_110_rows_are_badges(self):
        defs = ec.ach_defs(cfg())
        self.assertEqual((len(BADGES), len(OLD), len(NEW)), (110, 69, 41))
        self.assertEqual(sorted(a["id"] for a in defs), sorted(BY_ID))
        self.assertEqual({a["metric"] for a in defs if a["metric"] in NEW_METRICS}, set(NEW_METRICS))
        for m in NEW_METRICS:
            self.assertIn(m, ec.ACH_METRICS)
            self.assertTrue(ec.ACH_UNITS.get(m), m)
        for a in defs:
            if a["metric"] in NEW_METRICS:
                self.assertEqual((a["target"], a["money"], a["xp"]), tuple(BY_ID[a["id"]][k] for k in ("target", "money", "xp")))

    def test_an_unknown_metric_is_still_ignored(self):
        rows = [dict(BY_ID["job_1"]), {"id": "x_1", "name": "X", "metric": "jobs_week", "target": 1},
                {"id": "x_2", "name": "Y", "metric": "salt", "target": 1}]
        self.assertEqual([a["id"] for a in ec.ach_defs(cfg(rows))], ["job_1"])

    @unittest.skipUnless(os.path.exists(os.path.join(RELEASE, "career_config.61b.json")), "no release61 folder")
    def test_the_fixture_is_the_6_1b_list(self):
        with open(os.path.join(RELEASE, "career_config.61b.json"), encoding="utf-8") as f:
            rows = json.load(f)["achievements"]["list"]                # only this key is looked at
        self.assertEqual(rows, BADGES)
        path = os.path.join(RELEASE, "badges61.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.assertEqual(set(json.load(f)["new_metrics"]), set(NEW_METRICS))

    def test_own_page_catalog_and_progress(self):
        c = cfg()
        shop = {a["id"]: a for a in ec.ach_shop(c)}
        self.assertEqual((shop["job_25"]["target"], shop["job_25"]["unit"]), (25, "jobs done"))
        self.assertEqual((shop["map_5"]["unit"], shop["medal_gold_1"]["unit"]), ("% of the map driven", "routes with gold"))
        self.assertEqual((shop["job_500"]["name"], shop["job_500"]["target"], shop["job_500"]["unit"]), ("", None, ""))
        r = comp(start() + [job(A, "2026-12-21 10:00:00", "j1")], c)
        rows = {x["id"]: x for x in ec.ach_rows(r, A)}
        self.assertEqual(rows["job_1"]["earned"], "2026-12-21 10:00:00")
        self.assertEqual((rows["job_25"]["progress"], rows["delivery_10"]["progress"]), (1, 1))
        self.assertIsNone(rows["job_500"]["progress"])                 # hidden: no progress until earned


# ------------------------------------------------------------------------------------------------ career metrics
class CareerMetricTest(unittest.TestCase):
    def test_bronze_then_gold_at_their_runs(self):
        e = start() + [run(A, "2026-12-21 10:00:00", ms=68000), run(A, "2026-12-21 11:00:00", ms=59000),
                       run(B, "2026-12-21 12:00:00", ms=71000)]
        r = comp(e, cfg(medals=MEDALS))
        got = badges(r, A)
        self.assertEqual((got["medal_bronze_1"], got["medal_silver_1"], got["medal_gold_1"]),
                         ("2026-12-21 10:00:00", "2026-12-21 11:00:00", "2026-12-21 11:00:00"))
        self.assertFalse([i for i in badges(r, B) if i.startswith("medal_")])            # 71.000: no medal
        rows = {x["id"]: x["progress"] for x in ec.ach_rows(r, A)}
        self.assertEqual((rows["medal_bronze_10"], rows["medal_gold_5"]), (1, 1))
        off = comp(e, cfg(medals=dict(MEDALS, enabled=False)))                           # medals off: nothing
        self.assertFalse([i for i in badges(off, A) if i.startswith("medal_")])

    def test_a_daily_contract(self):
        c = cfg(contracts={"enabled": True, "start": "2026-12-01"})
        k = next(x for x in comp(HIST, c, at="2026-12-20 08:00:00")["contracts"]["items"] if x["type"] == "finish_route")
        kind, aid = k["route_key"].split(":")
        r = comp(HIST + [run(D, "2026-12-20 09:00:00", "4444"), run(D, "2026-12-20 10:00:00", aid, 999000, kind)], c,
                 at="2026-12-20 12:00:00")
        self.assertEqual(r["people"][D]["contracts"], 1)
        self.assertEqual(badges(r, D)["contracts_1"], "2026-12-20 10:00:00")
        self.assertNotIn("contracts_1", badges(r, C))

    def test_a_weekly_challenge(self):
        c = cfg(weekly={"enabled": True, "start": "2026-11-30", "slots": [["routes_week"], ["days_week"]]})
        e = HIST + [run(B, "2026-12-22 10:00:00", "1111", 64000), run(B, "2026-12-22 10:05:00", "2222", 99999),
                    run(B, "2026-12-23 10:00:00", "1111", 64500), run(B, "2026-12-24 10:00:00", "3333", 141000, "SPRINT")]
        r = comp(e, c, at="2026-12-24 12:00:00")
        self.assertEqual(r["people"][B]["weekly"], 1)
        self.assertEqual(badges(r, B)["weekly_1"], "2026-12-24 10:00:00")
        self.assertNotIn("weekly_1", badges(r, A))

    def test_club_race_and_club_win(self):
        e = start() + [led(A, "2026-12-21 10:00:00", "club_enter", entry="a0a0a0a0a1", level="club", fee=500, name="Club"),
                       led(B, "2026-12-21 10:01:00", "club_enter", entry="a0a0a0a0a2", level="club", fee=500, name="Club"),
                       race("2026-12-21 10:30:00", [(A, "finished"), (B, "finished"), (C, "finished")],
                            start="2026-12-21 10:20:00")]
        r = comp(e, cfg(club={"enabled": True}))
        self.assertEqual([(r["people"][s]["club_races"], r["people"][s]["club_wins"]) for s in (A, B, C)],
                         [(1, 1), (1, 0), (0, 0)])
        self.assertEqual((badges(r, A)["club_race_1"], badges(r, A)["club_win_1"], badges(r, B)["club_race_1"]),
                         ("2026-12-21 10:30:00",) * 3)
        self.assertNotIn("club_win_1", badges(r, B))
        self.assertNotIn("club_race_1", badges(r, C))                  # raced without an entry: no club race

    def test_crew_founded_joined_and_let_in_by_the_entry_test(self):
        c = cfg(crews={"enabled": True})
        e = start() + [led(A, "2026-12-21 10:00:00", "crew_create", crew=CREW, name="Night Shift", tag="NS"),
                       led(B, "2026-12-21 10:05:00", "crew_join", crew=CREW),
                       led(A, "2026-12-21 10:10:00", "crew_rules", crew=CREW, mode="test", gate="all", reqs=["stat:routes:2"]),
                       led(C, "2026-12-21 10:15:00", "crew_join", crew=CREW),         # 1 route: applies and waits
                       run(D, "2026-12-21 10:20:00", "2222"),                         # another driver's entry: still waits
                       run(C, "2026-12-21 10:30:00", "2222")]                         # 2 routes: let in after this entry
        r = comp(e, c)
        self.assertEqual(r["people"][C]["crew"], CREW)
        self.assertEqual((badges(r, A)["crew_1"], badges(r, B)["crew_1"], badges(r, C)["crew_1"]),
                         ("2026-12-21 10:00:00", "2026-12-21 10:05:00", "2026-12-21 10:30:00"))
        self.assertNotIn("crew_1", badges(r, D))
        # leaving takes nothing back (without the check right after the entry test, Cleo left before any badge check)
        trace = []
        r2 = comp(e + [led(C, "2026-12-21 11:00:00", "crew_leave", crew=CREW), run(C, "2026-12-21 11:30:00", "3333")], c,
                  trace=trace)
        self.assertEqual(r2["people"][C]["crew"], "")
        self.assertEqual(badges(r2, C)["crew_1"], "2026-12-21 10:30:00")
        self.assertEqual([x["at"] for x in trace if (x["sid"], x["kind"], x["key"]) == (C, "achievement", "crew_1")],
                         ["2026-12-21 10:30:00"])                       # paid once


# ------------------------------------------------------------------------------------------------ roleplay metrics
class RoleplayMetricTest(unittest.TestCase):
    def test_each_badge_at_the_entry_that_reaches_it(self):
        e = start() + rp_entries()
        r = comp(e, rp_cfg())
        a, b, c_, d = (badges(r, s) for s in (A, B, C, D))
        self.assertEqual((a["job_1"], a["delivery_10"], a["convoy_1"], a["rp_cars_5"]),
                         (at("2026-12-21", 480), at("2026-12-21", 570), at("2026-12-21", 600), at("2026-12-21", 611)))
        self.assertNotIn("convoy_10", a)
        self.assertEqual((b["taxi_10"], b["night_fare_10"], b["five_star_10"]),          # ride 4 had 4 stars, ride 11 is
                         (at("2026-12-22", 1290), at("2026-12-22", 1290), at("2026-12-22", 1300)))   # no night fare
        self.assertEqual((b["refuel_1"], b["refuel_25"], b["busted_1"]),
                         (at("2026-12-22", 600), at("2026-12-22", 624), at("2026-12-23", 600)))
        self.assertEqual((c_["job_1"], c_["delivery_10"], c_["job_25"], c_["course_1"], c_["busted_1"]),
                         (at("2026-12-21", 700), at("2026-12-21", 709), at("2026-12-21", 724), at("2026-12-21", 800),
                          at("2026-12-23", 620)))
        self.assertEqual((d["job_1"], d["delivery_10"], d["earned_100k"]), (at("2026-12-21", 900), at("2026-12-21", 990),
                                                                           at("2026-12-21", 1090)))
        self.assertEqual(d["fines_10"], at("2026-12-22", 345))         # the 10th received: the void 5th counts (D8a)
        self.assertEqual((a["bust_1"], a["bust_10"]), (at("2026-12-23", 600), at("2026-12-24", 690)))
        self.assertNotIn("bust_50", a)
        s = {sid: r["people"][sid]["rp"] for sid in NAMES}
        self.assertEqual((s[D]["fines_n"], s[D]["fines_voided"], s[A]["busts_n"], s[B]["busted_n"]), (10, 1, 10, 4))
        self.assertEqual((len(s[C]["jobs"]), s[C]["earned"], s[C]["job_days"]["2026-12-21"]), (26, 25000, 25))
        self.assertNotIn("earned_100k", c_)                            # the capped 26th job counts as a job, pays 0
        rows = {x["id"]: x["progress"] for x in ec.ach_rows(r, C)}
        self.assertEqual((rows["job_100"], rows["delivery_50"]), (26, 26))

    @unittest.skipUnless(HAVE_CELLS, "no eifel_cells.json next to this file")
    def test_map_percent_is_whole_percent_of_counted_cells(self):
        e = start() + map_entries()
        r = comp(e[:-1], rp_cfg())
        self.assertNotIn("map_2", badges(r, A))                         # 94 counted cells (+1 outside): 1 %
        self.assertEqual({x["id"]: x["progress"] for x in ec.ach_rows(r, A)}["map_2"], 1)
        r = comp(e, rp_cfg())
        self.assertEqual(badges(r, A)["map_2"], at("2026-12-21", 621))
        self.assertNotIn("map_5", badges(r, A))

    @unittest.skipUnless(HAVE_CELLS, "no eifel_cells.json next to this file")
    def test_map_percent_counts_each_cell_once(self):
        """6.1 review (2026-12-20): the map count is kept as the cells come in (rp_badge_add, no set intersection per
        entry): a cell repeated inside one entry or sent again later counts once, a cell outside the counted set not."""
        counted = sorted(ec.rp_counted(ec.merged_config({})))
        e = start() + [led(A, at("2026-12-21", 620), "rp_cells", cells=counted[:50] + counted[:10] + ["999:999"]),
                       led(A, at("2026-12-21", 621), "rp_cells", cells=counted[:60] + ["999:998", "999:998"]),
                       led(A, at("2026-12-21", 622), "rp_cells", cells=counted[60:94])]
        r = comp(e, rp_cfg())
        self.assertEqual(len(r["people"][A]["rp"]["cells"] & set(counted)), 94)
        self.assertNotIn("map_2", badges(r, A))                         # 94 of 4,703 counted cells: 1 %
        self.assertEqual({x["id"]: x["progress"] for x in ec.ach_rows(r, A)}["map_2"], 1)
        r = comp(e + [led(A, at("2026-12-21", 623), "rp_cells", cells=counted[90:95])], rp_cfg())
        self.assertEqual(badges(r, A)["map_2"], at("2026-12-21", 623))  # the 95th: 2 %

    @unittest.skipUnless(os.path.exists(_PROPOSED), "no PROPOSED_ROLEPLAY.json")
    def test_roleplay_switches_take_no_badge_back(self):
        """The roleplay badges come from what the fold kept, the same with every part on or roleplay off."""
        with open(_PROPOSED, encoding="utf-8") as f:
            block = json.load(f)["roleplay"]
        e = start() + rp_entries() + (map_entries() if HAVE_CELLS else [])
        on, off = comp(e, cfg(roleplay=block)), comp(e, rp_cfg())
        self.assertTrue(ec.rp_on(cfg(roleplay=block)))
        for sid in NAMES:
            self.assertEqual({k: v for k, v in badges(on, sid).items() if k in RP_IDS},
                             {k: v for k, v in badges(off, sid).items() if k in RP_IDS}, NAMES[sid])
        self.assertTrue(RP_IDS & set(badges(off, A)))

    def test_a_fine_paid_back_by_a_late_event_exit_keeps_speed_demon(self):
        """2026-12-20 (6.1 r3, D8a): fines = fines RECEIVED (applied + voided by an EVO event). An event's exit can come
        in after a fine inside it; the recompute then pays that fine back, but the hidden Speed Demon (0 money, 0 XP)
        stays where it was earned: no badge is ever taken back (round 2 counted applied fines only and took it back
        until the next fine)."""
        fines = [led(D, at("2026-12-22", 300 + 5 * i), "rp_fine", cam_id=f"cam{i}", kind="fixed", speed=80, limit=50,
                     money=100, points=0) for i in range(10)]
        exit_ = {"sig": "act|d|9", "type": "activity", "ts": at("2026-12-22", 319), "end": at("2026-12-22", 321), "sid": D,
                 "driver": "Dirk", "kind": "TIMEATTACK", "aid": "1111"}
        tb, ta = [], []
        before, after = comp(start() + fines, cfg(), trace=tb), comp(start() + fines + [exit_], cfg(), trace=ta)
        self.assertEqual((BY_ID["fines_10"]["money"], BY_ID["fines_10"]["xp"], BY_ID["fines_10"]["hidden"]), (0, 0, True))
        self.assertEqual(badges(before, D)["fines_10"], at("2026-12-22", 345))
        self.assertEqual(badges(after, D)["fines_10"], at("2026-12-22", 345))          # kept, at the same entry
        self.assertEqual((after["people"][D]["rp"]["fines_n"], after["people"][D]["rp"]["fines_voided"]), (9, 1))
        self.assertEqual(after["people"][D]["money"], before["people"][D]["money"] + 100)      # the fine paid back
        self.assertEqual([x["at"] for x in ta if x["kind"] == "achievement" and x["key"] == "fines_10"], [at("2026-12-22", 345)])
        again = comp(start() + fines + [exit_, led(D, at("2026-12-22", 400), "rp_fine", cam_id="cam10", kind="fixed",
                                                    speed=80, limit=50, money=100, points=0)], cfg())
        self.assertEqual(badges(again, D)["fines_10"], at("2026-12-22", 345))          # an 11th fine moves nothing
        every = {"sig": "act|d|10", "type": "activity", "ts": at("2026-12-22", 299), "end": at("2026-12-22", 346),
                 "sid": D, "driver": "Dirk", "kind": "TIMEATTACK", "aid": "1111"}
        void = comp(start() + fines + [every], cfg())                   # all ten inside one event: no money, still 10
        self.assertEqual((void["people"][D]["rp"]["fines_n"], void["people"][D]["rp"]["fines_voided"]), (0, 10))
        self.assertEqual(badges(void, D)["fines_10"], at("2026-12-22", 345))
        net = lambda r: r["people"][D]["money"] - (r["people"][D].get("rp") or {}).get("debt", 0)   # noqa: E731
        self.assertEqual(net(void), net(before) + 1000)                  # every fine paid back (wallet or debt)

    def test_no_roleplay_entries_no_roleplay_badges(self):
        r = comp(start() + HIST, cfg())
        for sid in NAMES:
            self.assertFalse(RP_IDS & set(badges(r, sid)))


class PoliceRecordPrivacyTest(unittest.TestCase):
    """2026-12-20 (6.1 r3, D8b): the police-record badges (metrics fines and busted: Speed Demon, Caught Red-Handed)
    never show with a driver's name in the public export: not in badge_latest, not in the public badge count, not in
    the recent list. The driver's own export (private_doc) keeps them all, the catalog keeps its anonymous earned_by
    count, and every other badge (the officer's bust badges too) shows as in 6.0."""
    POLICE = {"Speed Demon", "Caught Red-Handed"}

    def scenario(self):
        fines = [led(D, at("2026-12-22", 300 + 5 * i), "rp_fine", cam_id=f"cam{i}", kind="fixed", speed=80, limit=50,
                     money=100, points=0) for i in range(10)]
        bust = led(A, at("2026-12-22", 400), "rp_bust", target=D, target_pk=ec.private_key(D), stars=1, fine=500,
                   officer_pay=250, points=0)
        return start() + fines + [bust]

    def test_public_export_leaves_them_out_the_own_export_keeps_them(self):
        c = cfg()
        r = comp(self.scenario(), c)
        mine = badges(r, D)
        self.assertEqual({k for k in mine if BY_ID[k]["metric"] in ("fines", "busted")}, {"fines_10", "busted_1"})
        self.assertEqual((mine["fines_10"], mine["busted_1"]), (at("2026-12-22", 345), at("2026-12-22", 400)))
        pub = ec.export_doc(r, c)
        rows = {d["driver"]: d for d in pub["drivers"]}
        priv = ec.private_doc(r, c)["players"]
        dirk = priv[ec.private_key(D)]
        self.assertFalse(self.POLICE & set(rows["Dirk"]["badge_latest"]))
        self.assertEqual(rows["Dirk"]["badges"], len(mine) - 2)
        self.assertFalse([x for x in pub["recent"] if x["what"] in ("achievement: Speed Demon", "achievement: Caught Red-Handed")])
        self.assertEqual((dirk["badges"], dirk["badge_latest"][:2]), (len(mine), ["Caught Red-Handed", "Speed Demon"]))
        own = {x["id"]: x for x in dirk["achievements"]}
        self.assertEqual((own["fines_10"]["name"], own["busted_1"]["name"]), ("Speed Demon", "Caught Red-Handed"))
        self.assertIn("achievement: Speed Demon", [x["what"] for x in dirk["history"]])
        self.assertEqual(list(dirk)[:len(rows["Dirk"])], list(rows["Dirk"]))       # same keys, same order
        cat = {a["id"]: a for a in pub["achievements"]}
        self.assertEqual((cat["fines_10"]["earned_by"], cat["busted_1"]["earned_by"]), (1, 1))     # a count, no name
        self.assertIn("Long Arm of the Law", rows["Anna"]["badge_latest"])          # the officer's badge: public
        self.assertIn("achievement: Long Arm of the Law", [x["what"] for x in pub["recent"]])
        for s in (A, B, C):                                                         # no police badge: as in 6.0
            mine_pub, mine_priv = rows[NAMES[s]], priv[ec.private_key(s)]
            self.assertEqual((mine_pub["badges"], mine_pub["badge_latest"]), (mine_priv["badges"], mine_priv["badge_latest"]))
            self.assertEqual(mine_pub["badges"], len(badges(r, s)))

    def test_by_metric_not_by_the_hidden_flag(self):
        rows = [{"id": "first_route", "name": "First Finish", "metric": "routes", "target": 1},
                {"id": "fines_3", "name": "Three Tickets", "metric": "fines", "target": 3},
                {"id": "pulled_1", "name": "Pulled Over", "metric": "busted", "target": 1}]
        c = cfg(rows)
        r = comp(self.scenario(), c)
        self.assertEqual(set(badges(r, D)), {"first_route", "fines_3", "pulled_1"})
        pub = ec.export_doc(r, c)
        row = {d["driver"]: d for d in pub["drivers"]}["Dirk"]
        self.assertEqual((row["badges"], row["badge_latest"]), (1, ["First Finish"]))
        self.assertNotIn("Three Tickets", json.dumps(pub["recent"]))
        dirk = ec.private_doc(r, c)["players"][ec.private_key(D)]
        self.assertEqual((dirk["badges"], dirk["badge_latest"]), (3, ["Pulled Over", "Three Tickets", "First Finish"]))


class CheckOrderTest(unittest.TestCase):
    """6.1's faster badge check (each open metric read once per pass, the badges gone through only when one of them
    reached the smallest target still open for it) pays the same badges at the same entry in the same order as
    going through every badge: a badge's XP still completes a rank badge in the same pass when the rank badge
    comes later in the list, else in the next pass, both at that entry."""
    def rows(self, order):
        rows = {"R": {"id": "rank_weekend", "name": "R", "metric": "rank", "target": "Weekend Driver"},
                "C1": {"id": "cars_1", "name": "C1", "metric": "rp_cars", "target": 1, "money": 10, "xp": 100},
                "C3": {"id": "cars_3", "name": "C3", "metric": "rp_cars", "target": 3, "money": 10, "xp": 5},
                "C9": {"id": "cars_9", "name": "C9", "metric": "rp_cars", "target": 9, "money": 10, "xp": 5},
                "F": {"id": "finish_2", "name": "F", "metric": "finishes", "target": 2, "money": 10, "xp": 5}}
        return [dict(rows[k], order=i) for i, k in enumerate(order)]

    def paid(self, order, e):
        trace = []
        comp(e, cfg(self.rows(order)), trace=trace)
        return [(x["key"], x["at"]) for x in trace if x["sid"] == A and x["kind"] == "achievement"]

    def test_same_order_as_one_by_one(self):
        e = start() + [led(A, "2026-12-21 10:00:00", "rp_cars", cars=["Car 1", "Car 2", "Car 3"]),
                       run(A, "2026-12-21 11:00:00", "1002")]
        self.assertLess(comp(start(), cfg([]))["people"][A]["xp"], 100)
        t1, t2 = "2026-12-21 10:00:00", "2026-12-21 11:00:00"
        self.assertEqual(self.paid(["R", "C1", "C3", "C9", "F"], e),
                         [("cars_1", t1), ("cars_3", t1), ("rank_weekend", t1), ("finish_2", t2)])
        self.assertEqual(self.paid(["C1", "R", "C3", "C9", "F"], e),
                         [("cars_1", t1), ("rank_weekend", t1), ("cars_3", t1), ("finish_2", t2)])
        self.assertEqual(self.paid(["F", "C9", "C3", "C1", "R"], e),
                         [("cars_3", t1), ("cars_1", t1), ("rank_weekend", t1), ("finish_2", t2)])


# ------------------------------------------------------------------------------------------------ everything together
def big_cfg(badges=None, **over):
    return cfg(badges, medals=MEDALS, contracts={"enabled": True, "start": "2026-12-01"},
               weekly={"enabled": True, "start": "2026-11-30", "slots": [["routes_week"], ["days_week"]]},
               club={"enabled": True}, crews={"enabled": True}, **over)


def big_entries():
    """Every new metric at least once, next to races, records and ranks (Anna, Cleo and Dirk race every evening)."""
    e = HIST + start() + rp_entries() + (map_entries() if HAVE_CELLS else [])
    e += [run(A, "2026-12-21 10:00:00", ms=68000), run(A, "2026-12-21 11:00:00", ms=59000)]
    e += [run(B, "2026-12-22 10:00:00", "1111", 64000), run(B, "2026-12-22 10:05:00", "2222", 99999),
          run(B, "2026-12-23 10:00:00", "1111", 64500), run(B, "2026-12-24 10:00:00", "3333", 141000, "SPRINT")]
    e += [led(A, "2026-12-21 12:00:00", "club_enter", entry="a0a0a0a0a1", level="club", fee=500, name="Club"),
          led(B, "2026-12-21 12:01:00", "club_enter", entry="a0a0a0a0a2", level="club", fee=500, name="Club"),
          race("2026-12-21 12:30:00", [(A, "finished"), (B, "finished"), (C, "finished")], start="2026-12-21 12:20:00")]
    e += [led(A, "2026-12-21 13:00:00", "crew_create", crew=CREW, name="Night Shift", tag="NS"),
          led(B, "2026-12-21 13:05:00", "crew_join", crew=CREW),
          led(A, "2026-12-21 13:10:00", "crew_rules", crew=CREW, mode="test", gate="all", reqs=["stat:routes:5"]),
          led(D, "2026-12-21 13:15:00", "crew_join", crew=CREW)]
    e += [run(D, f"2026-12-2{d} 14:00:00", str(5000 + d)) for d in range(1, 6)]          # Dirk's 5th route: let in
    e += [race(f"2026-12-2{d} 20:00:00", [(C, "finished"), (D, "finished"), (A, "finished")], aid=str(7000 + d))
          for d in range(1, 8)]
    return e


def strip(doc):
    doc = json.loads(json.dumps(doc, default=list))
    doc.pop("updated", None)
    return doc


class TogetherTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e, cls.c = big_entries(), big_cfg()
        cls.r = comp(cls.e, cls.c)

    def test_every_new_metric_is_earned_in_the_scenario(self):
        got = {BY_ID[k]["metric"] for s in NAMES for k in badges(self.r, s)} & set(NEW_METRICS)
        self.assertEqual(got, set(NEW_METRICS) - (set() if HAVE_CELLS else {"map_pct"}))
        self.assertEqual(self.r["people"][D]["crew"], CREW)
        self.assertEqual(badges(self.r, D)["crew_1"], "2026-12-24 14:00:00")     # let in after the run of his 5th route

    def test_deterministic_whatever_the_order_and_repeats(self):
        e = copy.deepcopy(self.e)
        random.Random(61).shuffle(e)
        e += copy.deepcopy(e[:15])                                  # an entry read twice (same sig) counts once
        r2 = comp(e, self.c)
        for s in NAMES:
            self.assertEqual(badges(r2, s), badges(self.r, s), NAMES[s])
        self.assertEqual(strip(ec.export_doc(r2, self.c)), strip(ec.export_doc(self.r, self.c)))
        self.assertEqual(strip(ec.private_doc(r2, self.c)), strip(ec.private_doc(self.r, self.c)))

    def test_never_lost_moved_or_paid_twice_as_the_ledger_grows(self):
        order = sorted(self.e, key=lambda x: (x["ts"], int(x.get("seq") or 0), x["sig"]))
        prev = {}
        for k in list(range(8, len(order), 9)) + [len(order)]:
            trace = []
            r = comp(order[:k], self.c, trace=trace)
            paid = [(x["sid"], x["key"], x["at"]) for x in trace if x["kind"] == "achievement"]
            have = {(s, i, stamp) for s in NAMES for i, stamp in badges(r, s).items()}
            self.assertEqual(sorted(paid), sorted(have), k)          # every badge paid exactly once
            for (s, i, stamp) in prev:
                self.assertIn((s, i, stamp), have, k)                 # never lost, never moved
            prev = have
        self.assertGreater(len(prev), 60)

    def test_the_69_old_badges_are_unchanged(self):
        r69 = comp(self.e, big_cfg(OLD))
        debt = lambda p: (p.get("rp") or {}).get("debt", 0)        # noqa: E731 - fines take what the wallet holds
        for s in NAMES:
            old, new = badges(r69, s), badges(self.r, s)
            self.assertEqual({k: v for k, v in old.items() if k not in RANK_IDS},
                             {k: v for k, v in new.items() if BY_ID[k]["metric"] not in NEW_METRICS and k not in RANK_IDS})
            for k, v in old.items():
                if k in RANK_IDS:
                    self.assertLessEqual(new[k], v)                   # the new badges' XP can only bring a rank forward
            extra = [k for k in new if k not in old]
            p69, p110 = r69["people"][s], self.r["people"][s]
            self.assertEqual(p110["xp"] - p69["xp"], sum(BY_ID[k]["xp"] for k in extra), NAMES[s])
            self.assertEqual((p110["money"] - debt(p110)) - (p69["money"] - debt(p69)),
                             sum(BY_ID[k]["money"] for k in extra), NAMES[s])
        self.assertTrue(any(k in RANK_IDS for s in NAMES for k in badges(self.r, s)))

    def test_public_export_has_no_private_data(self):
        doc = ec.export_doc(self.r, self.c)
        blob = json.dumps(doc, ensure_ascii=False)
        self.assertFalse(STEAM.search(blob), "no Steam ID in the public export")
        for s in NAMES:
            self.assertNotIn(ec.private_key(s), blob)
        cat = {a["id"]: a for a in doc["achievements"]}
        self.assertEqual((cat["fines_10"]["name"], cat["fines_10"]["desc"], cat["fines_10"]["earned_by"]),
                         ("Speed Demon", "", 1))                    # hidden: the name once earned, never the condition
        self.assertNotIn("job_500", cat)
        self.assertEqual((doc["achievements_total"], doc["achievements_hidden"]),
                         (110, sum(1 for b in BADGES if b.get("hidden") and b["id"] not in cat)))
        mine = {x["id"]: x for x in ec.private_doc(self.r, self.c)["players"][ec.private_key(D)]["achievements"]}
        self.assertEqual((mine["fines_10"]["name"], mine["fines_10"]["desc"]), ("Speed Demon", "Collect 10 speed camera fines"))

    @unittest.skipUnless(os.path.exists(_PROPOSED) and HAVE_CELLS, "no PROPOSED_ROLEPLAY.json / eifel_cells.json")
    def test_public_export_with_roleplay_on_has_no_private_data(self):
        with open(_PROPOSED, encoding="utf-8") as f:
            c = big_cfg(roleplay=json.load(f)["roleplay"])
        r = comp(self.e, c)
        self.assertEqual({k for s in NAMES for k in badges(r, s)}, {k for s in NAMES for k in badges(self.r, s)})
        blob = json.dumps(ec.export_doc(r, c), ensure_ascii=False)
        self.assertFalse(STEAM.search(blob), "no Steam ID in the public export")
        R = ec._rp_mod()
        for s in NAMES:
            self.assertNotIn(ec.private_key(s), blob)
            self.assertNotIn(R.driver_key_for(ec.private_key(s)), blob)
        self.assertNotIn('"kept"', blob)                             # the map bitmap is the driver's own


if __name__ == "__main__":
    unittest.main()
