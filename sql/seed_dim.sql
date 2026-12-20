-- 由 Steam六类游戏Top50名单.xlsx 生成，勿手改；名单变了就重新生成
-- 规模：6 个品类 / 246 个游戏 / 300 条品类关系
-- 可重复执行：全部 INSERT IGNORE，已有行不会重复插入

-- 数据处理说明：
--   · 名单中 3 行为合集包，AppID 单元格含多个用逗号分隔的 ID，
--     此处取第一个（主程序）作为 app_id，原始值记录在下方，便于回溯
--     行87   沙盒类          #36 Batman: Arkham Collection -> app_id=35140（原值 35140,200260,208650,367480）
--     行90   沙盒类          #39 Fallout 4: Game of the Year Edition -> app_id=377160（原值 377160,435870,435880,435881,480630,480631,490650）
--     行187  动作冒险类        #36 Batman: Arkham Collection -> app_id=35140（原值 35140,200260,208650,367480）
--   · 同一游戏可属多个品类（如 Batman 同时在沙盒类与动作冒险类），由桥表主键去重
--   · 沙盒类第 39 名「Fallout 4: Game of the Year Edition」与第 15 名「Fallout 4」同为 app_id=377160，
--     同品类内 (app_id, category_id) 只能有一个排名，故保留第 15 名、丢弃第 39 名；
--     因此桥表实为 299 行，沙盒类实际 49 个游戏（待名单维护人确认是否补一个替补游戏）

-- 跨品类出现的游戏（51 个）：
--   app_id=2868840 Slay the Spire 2 出现在 2 个品类
--   app_id=3784030 RACCOIN: Coin Pusher Roguelike 出现在 2 个品类
--   app_id=2379780 Balatro 出现在 2 个品类
--   app_id=3856460 Cursed Words: The Word Game That Isn't 出现在 2 个品类
--   app_id=1557740 ROUNDS 出现在 2 个品类
--   app_id=2784470 9 Kings 出现在 2 个品类
--   app_id=3917700 Dicevaders 出现在 2 个品类
--   app_id=2289750 Super Fantasy Kingdom 出现在 2 个品类
--   app_id=4075620 Combolands: Roguelike Citybuilder 出现在 2 个品类
--   app_id=3265700 Vampire Crawlers: The Turbo Wildcard from Vampire Survivors 出现在 2 个品类
--   app_id=2097570 StarVaders 出现在 2 个品类
--   app_id=2742830 Monster Train 2 出现在 2 个品类
--   app_id=646570 Slay the Spire 出现在 2 个品类
--   app_id=2026820 Die in the Dungeon 出现在 2 个品类
--   app_id=1385380 Across the Obelisk 出现在 2 个品类
--   app_id=2483700 HARMA 出现在 2 个品类
--   app_id=1174180 Red Dead Redemption 2 出现在 2 个品类
--   app_id=438100 VRChat 出现在 2 个品类
--   app_id=3240220 Grand Theft Auto V Enhanced 出现在 2 个品类
--   app_id=4262460 ROB RUN 出现在 2 个品类
--   app_id=2483190 Forza Horizon 6 出现在 3 个品类
--   app_id=394360 Hearts of Iron IV 出现在 2 个品类
--   app_id=294100 RimWorld 出现在 2 个品类
--   app_id=2537590 Microsoft Flight Simulator 2024 出现在 2 个品类
--   app_id=518790 theHunter: Call of the Wild™ 出现在 3 个品类
--   app_id=1203620 Enshrouded 出现在 2 个品类
--   app_id=377160 Fallout 4 出现在 3 个品类
--   app_id=1172710 Dune: Awakening 出现在 2 个品类
--   app_id=252490 Rust 出现在 2 个品类
--   app_id=2661300 Grounded 2 出现在 2 个品类
--   app_id=2139460 Once Human 出现在 2 个品类
--   app_id=292030 The Witcher 3: Wild Hunt — Remastered 出现在 2 个品类
--   app_id=582660 Black Desert 出现在 2 个品类
--   app_id=35140 Batman: Arkham Collection 出现在 2 个品类
--   app_id=4080220 EA SPORTS FC™ 27 出现在 2 个品类
--   app_id=1289670 EA Play 出现在 2 个品类
--   app_id=3321460 Crimson Desert Enhanced 出现在 2 个品类
--   app_id=3751260 The Blood of Dawnwalker 出现在 2 个品类
--   app_id=1771300 Kingdom Come: Deliverance II 出现在 2 个品类
--   app_id=2215430 Ghost of Tsushima DIRECTOR'S CUT 出现在 2 个品类
--   app_id=2909400 FINAL FANTASY VII REBIRTH 出现在 2 个品类
--   app_id=3564740 Where Winds Meet 出现在 2 个品类
--   app_id=2623190 The Elder Scrolls IV: Oblivion Remastered 出现在 2 个品类
--   app_id=1716740 Starfield 出现在 2 个品类
--   app_id=2651280 Marvel's Spider-Man 2 出现在 2 个品类
--   app_id=2668510 Red Dead Redemption 出现在 2 个品类
--   app_id=990080 Hogwarts Legacy 出现在 2 个品类
--   app_id=3280350 DEATH STRANDING 2: ON THE BEACH 出现在 2 个品类
--   app_id=1817070 Marvel’s Spider-Man Remastered 出现在 2 个品类
--   app_id=2322010 God of War Ragnarök 出现在 2 个品类
--   app_id=3669870 CONTROL Resonant 出现在 2 个品类

USE steam;

-- 1. 品类
INSERT IGNORE INTO dim_category (category_name, sort_order) VALUES
  ('卡牌类', 1),
  ('沙盒类', 2),
  ('体育类', 3),
  ('动作冒险类', 4),
  ('Roguelike卡牌构建', 5),
  ('开放世界', 6);

-- 2. 游戏（仅名单字段，其余由详情采集回填）
INSERT IGNORE INTO dim_game (app_id, game_name) VALUES
  (12210, 'Grand Theft Auto IV: The Complete Edition'),
  (22380, 'Fallout: New Vegas'),
  (35140, 'Batman: Arkham Collection'),
  (39210, 'FINAL FANTASY XIV Online'),
  (108600, 'Project Zomboid'),
  (208650, 'Batman™: Arkham Knight'),
  (211500, 'RaceRoom Racing Experience'),
  (236850, 'Europa Universalis IV'),
  (244210, 'Assetto Corsa'),
  (252490, 'Rust'),
  (255710, 'Cities: Skylines'),
  (266410, 'iRacing'),
  (281990, 'Stellaris'),
  (284160, 'BeamNG.drive'),
  (286160, 'Tabletop Simulator'),
  (292030, 'The Witcher 3: Wild Hunt — Remastered'),
  (294100, 'RimWorld'),
  (306130, 'The Elder Scrolls® Online'),
  (329110, 'Gems of War - Puzzle RPG'),
  (368260, 'Marvel''s Midnight Suns'),
  (374320, 'DARK SOULS™ III'),
  (376210, 'The Isle'),
  (377160, 'Fallout 4'),
  (380600, 'Fishing Planet'),
  (394360, 'Hearts of Iron IV'),
  (410340, 'Liftoff®: FPV Drone Racing'),
  (413150, 'Stardew Valley'),
  (427520, 'Factorio'),
  (431240, 'Golf With Your Friends'),
  (438100, 'VRChat'),
  (440900, 'Conan Exiles Enhanced'),
  (456670, 'Hand of Fate 2'),
  (470220, 'UNO'),
  (489830, 'The Elder Scrolls V: Skyrim Special Edition'),
  (518790, 'theHunter: Call of the Wild™'),
  (526870, 'Satisfactory'),
  (553850, 'HELLDIVERS™ 2'),
  (582660, 'Black Desert'),
  (620980, 'Beat Saber'),
  (646570, 'Slay the Spire'),
  (690790, 'DiRT Rally 2.0'),
  (799960, 'Wizard101'),
  (805550, 'Assetto Corsa Competizione'),
  (886250, 'Vegas Infinite by PokerStars'),
  (934700, 'Dead Island 2'),
  (960090, 'Bloons TD 6'),
  (962130, 'Grounded'),
  (965580, 'Root'),
  (990080, 'Hogwarts Legacy'),
  (1026680, 'FINAL FANTASY VIII - REMASTERED'),
  (1076200, 'Roguebook'),
  (1085660, 'Destiny 2'),
  (1091500, 'Cyberpunk 2077'),
  (1092790, 'Inscryption'),
  (1150640, 'Yu-Gi-Oh! Legacy of the Duelist : Link Evolution'),
  (1151340, 'Fallout 76'),
  (1158310, 'Crusader Kings III'),
  (1172710, 'Dune: Awakening'),
  (1174180, 'Red Dead Redemption 2'),
  (1201830, 'For The Warp'),
  (1203620, 'Enshrouded'),
  (1205970, 'MX vs ATV Legends'),
  (1222670, 'The Sims™ 4'),
  (1222680, 'Need for Speed™ Heat'),
  (1245620, 'ELDEN RING'),
  (1256670, 'Library Of Ruina'),
  (1259420, 'Days Gone'),
  (1265820, 'Fights in Tight Spaces'),
  (1285190, 'Borderlands 4'),
  (1286830, 'STAR WARS™: The Old Republic™'),
  (1289670, 'EA Play'),
  (1292630, '3on3 FreeStyle: Rebound'),
  (1374490, 'RuneScape: Dragonwilds'),
  (1385380, 'Across the Obelisk'),
  (1401590, 'Disney Dreamlight Valley'),
  (1404850, 'Luck be a Landlord'),
  (1426210, 'It Takes Two'),
  (1449850, 'Yu-Gi-Oh! Master Duel'),
  (1455630, 'THE GAME OF LIFE 2'),
  (1462040, 'FINAL FANTASY VII REMAKE INTERGRADE'),
  (1478500, 'Big Walk'),
  (1487210, 'Super Mega Baseball™ 4'),
  (1533420, 'Neon White'),
  (1551360, 'Forza Horizon 5'),
  (1557740, 'ROUNDS'),
  (1566200, 'Tape to Tape'),
  (1588550, 'Cairn'),
  (1593500, 'God of War'),
  (1617400, 'The Bazaar'),
  (1623730, 'Palworld'),
  (1636440, 'SILENT HILL: Townfall'),
  (1659040, 'HITMAN World of Assassination'),
  (1659420, 'UNCHARTED™: Legacy of Thieves Collection'),
  (1665460, 'eFootball™'),
  (1689500, 'Dune: Imperium'),
  (1693980, 'Dead Space'),
  (1716740, 'Starfield'),
  (1771300, 'Kingdom Come: Deliverance II'),
  (1774580, 'STAR WARS Jedi: Survivor™'),
  (1799840, 'Queen''s Domain'),
  (1808500, 'ARC Raiders'),
  (1817070, 'Marvel’s Spider-Man Remastered'),
  (1817190, 'Marvel’s Spider-Man: Miles Morales'),
  (1826420, 'CarX Drift Racing Online 2'),
  (1846380, 'Need for Speed™ Unbound'),
  (1858720, 'Message From Aliens'),
  (1867240, 'WARDOGS'),
  (1874880, 'Arma Reforger'),
  (1879270, 'Into the Crypt'),
  (1888930, 'The Last of Us™ Part I'),
  (1895880, 'Ratchet & Clank: Rift Apart'),
  (1948280, 'Stacklands'),
  (1962663, 'Call of Duty®: Warzone™'),
  (1962700, 'Subnautica 2'),
  (1970580, 'Backpack Hero'),
  (1997040, 'MARVEL SNAP'),
  (2001120, 'Split Fiction'),
  (2026820, 'Die in the Dungeon'),
  (2054970, 'Dragon''s Dogma 2'),
  (2084000, 'Shogun Showdown'),
  (2097570, 'StarVaders'),
  (2118810, 'Breachway'),
  (2124120, 'SULFUR'),
  (2124490, 'SILENT HILL 2'),
  (2138720, 'REMATCH'),
  (2139460, 'Once Human'),
  (2141910, 'Magic: The Gathering Arena'),
  (2151290, 'Football Coach: College Dynasty'),
  (2174510, 'Backseat Champions'),
  (2183900, 'Warhammer 40,000: Space Marine 2'),
  (2215200, 'LEGO® Batman™: Legacy of the Dark Knight'),
  (2215430, 'Ghost of Tsushima DIRECTOR''S CUT'),
  (2289750, 'Super Fantasy Kingdom'),
  (2290180, 'Riders Republic'),
  (2322010, 'God of War Ragnarök'),
  (2356780, 'Dungeon Clawler'),
  (2379780, 'Balatro'),
  (2385530, 'PGA TOUR 2K25'),
  (2395210, 'Tony Hawk''s™ Pro Skater™ 1 + 2'),
  (2399420, 'Le Mans Ultimate'),
  (2399830, 'ARK: Survival Ascended'),
  (2417610, 'METAL GEAR SOLID Δ: SNAKE EATER'),
  (2420110, 'Horizon Forbidden West™ Complete Edition'),
  (2427450, 'Flick Shot Rogues'),
  (2427700, 'Backpack Battles'),
  (2440510, 'Forza Motorsport'),
  (2459550, 'Emberward'),
  (2477010, 'Ticket to Ride®'),
  (2482760, 'Hunting Simulator 3'),
  (2483190, 'Forza Horizon 6'),
  (2483700, 'HARMA'),
  (2486820, 'Sonic Racing: CrossWorlds'),
  (2531310, 'The Last of Us™ Part II Remastered'),
  (2537590, 'Microsoft Flight Simulator 2024'),
  (2545710, 'Tony Hawk''s™ Pro Skater™ 3 + 4'),
  (2623190, 'The Elder Scrolls IV: Oblivion Remastered'),
  (2638080, 'Annihilated'),
  (2651280, 'Marvel''s Spider-Man 2'),
  (2661300, 'Grounded 2'),
  (2668510, 'Red Dead Redemption'),
  (2677660, 'Indiana Jones and the Great Circle'),
  (2738490, 'Sol Cesto'),
  (2739990, 'Mahjong Soul'),
  (2742830, 'Monster Train 2'),
  (2769570, 'Fable'),
  (2784470, '9 Kings'),
  (2789810, 'Bingle Bingle'),
  (2807960, 'Battlefield™ 6'),
  (2824490, 'He is Coming'),
  (2842040, 'Star Wars Outlaws'),
  (2868840, 'Slay the Spire 2'),
  (2870340, 'Decktamer'),
  (2878600, 'Harry Potter: Quidditch Champions'),
  (2909400, 'FINAL FANTASY VII REBIRTH'),
  (2929250, 'over the hill'),
  (2947440, 'SILENT HILL f'),
  (2958130, 'Jurassic World Evolution 3'),
  (3010850, 'Gears of War: E-Day'),
  (3013550, 'Yu-Gi-Oh! EARLY DAYS COLLECTION'),
  (3052450, 'Morimens'),
  (3057670, 'Pluto'),
  (3058630, 'Assetto Corsa EVO'),
  (3059520, 'F1® 25'),
  (3070070, 'TCG Card Shop Simulator'),
  (3100370, 'Black Jacket'),
  (3164330, 'Infinity Nikki'),
  (3188660, 'Motocross The Game'),
  (3205380, 'Omelet You Cook'),
  (3219010, 'Fogpiercer'),
  (3219030, 'Planet Zoo 2'),
  (3224770, 'Umamusume: Pretty Derby'),
  (3240220, 'Grand Theft Auto V Enhanced'),
  (3265700, 'Vampire Crawlers: The Turbo Wildcard from Vampire Survivors'),
  (3271280, 'Shroom and Gloom'),
  (3280350, 'DEATH STRANDING 2: ON THE BEACH'),
  (3321460, 'Crimson Desert Enhanced'),
  (3393110, 'AION 2'),
  (3393280, 'Anime Shop Simulator ✨'),
  (3435260, 'Dice With Death'),
  (3446770, 'Sakura Arms ~Radiant Duels~'),
  (3446920, 'Mecharashi'),
  (3489700, 'Stellar Blade™'),
  (3504050, 'Hillthorn'),
  (3509230, 'Gambonanza'),
  (3564740, 'Where Winds Meet'),
  (3634710, 'DWARRF: A Pinball Roguelike'),
  (3636060, 'RogueDiceR'),
  (3669870, 'CONTROL Resonant'),
  (3727090, 'Horses of Hoofprint Bay'),
  (3734290, 'Goblin Sushi'),
  (3740090, 'Bruisers 2D Boxing'),
  (3749130, 'Tower Tactics II'),
  (3751260, 'The Blood of Dawnwalker'),
  (3768760, '007 First Light'),
  (3784030, 'RACCOIN: Coin Pusher Roguelike'),
  (3856460, 'Cursed Words: The Word Game That Isn''t'),
  (3892270, 'Gamble With Your Friends'),
  (3917090, 'Assetto Corsa Rally'),
  (3917700, 'Dicevaders'),
  (3940610, 'EA SPORTS™ Madden NFL 27'),
  (4032350, 'EA SPORTS™ College Football 27'),
  (4045750, 'Out of the Park Baseball 27'),
  (4066520, 'Trust Your Gut'),
  (4069520, 'Super Battle Golf'),
  (4075620, 'Combolands: Roguelike Citybuilder'),
  (4078430, 'STAR WARS: Galactic Racer™'),
  (4080220, 'EA SPORTS FC™ 27'),
  (4126040, 'Aniimo'),
  (4150860, 'The Loopler'),
  (4162040, 'Zenless Zone Zero'),
  (4262460, 'ROB RUN'),
  (4268590, 'Func Key'),
  (4282500, 'hololive Dreams'),
  (4356430, 'NBA 2K27'),
  (4406280, 'the cabin game'),
  (4493130, 'Ski-E-O! Ski Resort Tycoon'),
  (4530370, 'Football Manager 27'),
  (4555040, 'Sushiamo'),
  (4679490, 'Mirrorbane'),
  (4732690, 'Arknights: Endfield'),
  (4883590, 'iRacing® Studios NASCAR 26'),
  (4966990, 'Arcane Abyss'),
  (4990940, 'PC Store Together'),
  (5037200, 'just volleyball'),
  (5189950, 'Winx Club - Moonlight Quest'),
  (5335510, 'Moon Sweepers');

-- 3. 游戏-品类关系 + Top50 排名
INSERT IGNORE INTO bridge_game_category (app_id, category_id, top_rank)
SELECT v.app_id, v.category_id, v.top_rank FROM (
  SELECT 3052450 AS app_id, 1 AS category_id, 1 AS top_rank UNION ALL
  SELECT 2868840 AS app_id, 1 AS category_id, 2 AS top_rank UNION ALL
  SELECT 2141910 AS app_id, 1 AS category_id, 3 AS top_rank UNION ALL
  SELECT 1449850 AS app_id, 1 AS category_id, 4 AS top_rank UNION ALL
  SELECT 3892270 AS app_id, 1 AS category_id, 5 AS top_rank UNION ALL
  SELECT 799960 AS app_id, 1 AS category_id, 6 AS top_rank UNION ALL
  SELECT 286160 AS app_id, 1 AS category_id, 7 AS top_rank UNION ALL
  SELECT 4406280 AS app_id, 1 AS category_id, 8 AS top_rank UNION ALL
  SELECT 3784030 AS app_id, 1 AS category_id, 9 AS top_rank UNION ALL
  SELECT 965580 AS app_id, 1 AS category_id, 10 AS top_rank UNION ALL
  SELECT 2379780 AS app_id, 1 AS category_id, 11 AS top_rank UNION ALL
  SELECT 2739990 AS app_id, 1 AS category_id, 12 AS top_rank UNION ALL
  SELECT 3446770 AS app_id, 1 AS category_id, 13 AS top_rank UNION ALL
  SELECT 3856460 AS app_id, 1 AS category_id, 14 AS top_rank UNION ALL
  SELECT 3271280 AS app_id, 1 AS category_id, 15 AS top_rank UNION ALL
  SELECT 3070070 AS app_id, 1 AS category_id, 16 AS top_rank UNION ALL
  SELECT 1026680 AS app_id, 1 AS category_id, 17 AS top_rank UNION ALL
  SELECT 2638080 AS app_id, 1 AS category_id, 18 AS top_rank UNION ALL
  SELECT 1557740 AS app_id, 1 AS category_id, 19 AS top_rank UNION ALL
  SELECT 2784470 AS app_id, 1 AS category_id, 20 AS top_rank UNION ALL
  SELECT 1533420 AS app_id, 1 AS category_id, 21 AS top_rank UNION ALL
  SELECT 1689500 AS app_id, 1 AS category_id, 22 AS top_rank UNION ALL
  SELECT 470220 AS app_id, 1 AS category_id, 23 AS top_rank UNION ALL
  SELECT 3013550 AS app_id, 1 AS category_id, 24 AS top_rank UNION ALL
  SELECT 1455630 AS app_id, 1 AS category_id, 25 AS top_rank UNION ALL
  SELECT 3917700 AS app_id, 1 AS category_id, 26 AS top_rank UNION ALL
  SELECT 1948280 AS app_id, 1 AS category_id, 27 AS top_rank UNION ALL
  SELECT 2289750 AS app_id, 1 AS category_id, 28 AS top_rank UNION ALL
  SELECT 368260 AS app_id, 1 AS category_id, 29 AS top_rank UNION ALL
  SELECT 4075620 AS app_id, 1 AS category_id, 30 AS top_rank UNION ALL
  SELECT 1997040 AS app_id, 1 AS category_id, 31 AS top_rank UNION ALL
  SELECT 3265700 AS app_id, 1 AS category_id, 32 AS top_rank UNION ALL
  SELECT 1092790 AS app_id, 1 AS category_id, 33 AS top_rank UNION ALL
  SELECT 2477010 AS app_id, 1 AS category_id, 34 AS top_rank UNION ALL
  SELECT 886250 AS app_id, 1 AS category_id, 35 AS top_rank UNION ALL
  SELECT 2097570 AS app_id, 1 AS category_id, 36 AS top_rank UNION ALL
  SELECT 1150640 AS app_id, 1 AS category_id, 37 AS top_rank UNION ALL
  SELECT 2742830 AS app_id, 1 AS category_id, 38 AS top_rank UNION ALL
  SELECT 646570 AS app_id, 1 AS category_id, 39 AS top_rank UNION ALL
  SELECT 1256670 AS app_id, 1 AS category_id, 40 AS top_rank UNION ALL
  SELECT 3393280 AS app_id, 1 AS category_id, 41 AS top_rank UNION ALL
  SELECT 4282500 AS app_id, 1 AS category_id, 42 AS top_rank UNION ALL
  SELECT 2026820 AS app_id, 1 AS category_id, 43 AS top_rank UNION ALL
  SELECT 1385380 AS app_id, 1 AS category_id, 44 AS top_rank UNION ALL
  SELECT 1617400 AS app_id, 1 AS category_id, 45 AS top_rank UNION ALL
  SELECT 329110 AS app_id, 1 AS category_id, 46 AS top_rank UNION ALL
  SELECT 1858720 AS app_id, 1 AS category_id, 47 AS top_rank UNION ALL
  SELECT 3504050 AS app_id, 1 AS category_id, 48 AS top_rank UNION ALL
  SELECT 3446920 AS app_id, 1 AS category_id, 49 AS top_rank UNION ALL
  SELECT 2483700 AS app_id, 1 AS category_id, 50 AS top_rank UNION ALL
  SELECT 1174180 AS app_id, 2 AS category_id, 1 AS top_rank UNION ALL
  SELECT 438100 AS app_id, 2 AS category_id, 2 AS top_rank UNION ALL
  SELECT 3240220 AS app_id, 2 AS category_id, 3 AS top_rank UNION ALL
  SELECT 4262460 AS app_id, 2 AS category_id, 4 AS top_rank UNION ALL
  SELECT 281990 AS app_id, 2 AS category_id, 5 AS top_rank UNION ALL
  SELECT 1222670 AS app_id, 2 AS category_id, 6 AS top_rank UNION ALL
  SELECT 1158310 AS app_id, 2 AS category_id, 7 AS top_rank UNION ALL
  SELECT 2483190 AS app_id, 2 AS category_id, 8 AS top_rank UNION ALL
  SELECT 394360 AS app_id, 2 AS category_id, 9 AS top_rank UNION ALL
  SELECT 294100 AS app_id, 2 AS category_id, 10 AS top_rank UNION ALL
  SELECT 1401590 AS app_id, 2 AS category_id, 11 AS top_rank UNION ALL
  SELECT 2537590 AS app_id, 2 AS category_id, 12 AS top_rank UNION ALL
  SELECT 518790 AS app_id, 2 AS category_id, 13 AS top_rank UNION ALL
  SELECT 1203620 AS app_id, 2 AS category_id, 14 AS top_rank UNION ALL
  SELECT 377160 AS app_id, 2 AS category_id, 15 AS top_rank UNION ALL
  SELECT 1172710 AS app_id, 2 AS category_id, 16 AS top_rank UNION ALL
  SELECT 2807960 AS app_id, 2 AS category_id, 17 AS top_rank UNION ALL
  SELECT 252490 AS app_id, 2 AS category_id, 18 AS top_rank UNION ALL
  SELECT 2661300 AS app_id, 2 AS category_id, 19 AS top_rank UNION ALL
  SELECT 2139460 AS app_id, 2 AS category_id, 20 AS top_rank UNION ALL
  SELECT 292030 AS app_id, 2 AS category_id, 21 AS top_rank UNION ALL
  SELECT 960090 AS app_id, 2 AS category_id, 22 AS top_rank UNION ALL
  SELECT 582660 AS app_id, 2 AS category_id, 23 AS top_rank UNION ALL
  SELECT 236850 AS app_id, 2 AS category_id, 24 AS top_rank UNION ALL
  SELECT 2399830 AS app_id, 2 AS category_id, 25 AS top_rank UNION ALL
  SELECT 3164330 AS app_id, 2 AS category_id, 26 AS top_rank UNION ALL
  SELECT 1962700 AS app_id, 2 AS category_id, 27 AS top_rank UNION ALL
  SELECT 255710 AS app_id, 2 AS category_id, 28 AS top_rank UNION ALL
  SELECT 108600 AS app_id, 2 AS category_id, 29 AS top_rank UNION ALL
  SELECT 1659040 AS app_id, 2 AS category_id, 30 AS top_rank UNION ALL
  SELECT 2958130 AS app_id, 2 AS category_id, 31 AS top_rank UNION ALL
  SELECT 1374490 AS app_id, 2 AS category_id, 32 AS top_rank UNION ALL
  SELECT 413150 AS app_id, 2 AS category_id, 33 AS top_rank UNION ALL
  SELECT 376210 AS app_id, 2 AS category_id, 34 AS top_rank UNION ALL
  SELECT 284160 AS app_id, 2 AS category_id, 35 AS top_rank UNION ALL
  SELECT 35140 AS app_id, 2 AS category_id, 36 AS top_rank UNION ALL
  SELECT 208650 AS app_id, 2 AS category_id, 37 AS top_rank UNION ALL
  SELECT 440900 AS app_id, 2 AS category_id, 38 AS top_rank UNION ALL
  SELECT 377160 AS app_id, 2 AS category_id, 39 AS top_rank UNION ALL
  SELECT 962130 AS app_id, 2 AS category_id, 40 AS top_rank UNION ALL
  SELECT 12210 AS app_id, 2 AS category_id, 41 AS top_rank UNION ALL
  SELECT 427520 AS app_id, 2 AS category_id, 42 AS top_rank UNION ALL
  SELECT 4990940 AS app_id, 2 AS category_id, 43 AS top_rank UNION ALL
  SELECT 4493130 AS app_id, 2 AS category_id, 44 AS top_rank UNION ALL
  SELECT 3219030 AS app_id, 2 AS category_id, 45 AS top_rank UNION ALL
  SELECT 526870 AS app_id, 2 AS category_id, 46 AS top_rank UNION ALL
  SELECT 1623730 AS app_id, 2 AS category_id, 47 AS top_rank UNION ALL
  SELECT 1874880 AS app_id, 2 AS category_id, 48 AS top_rank UNION ALL
  SELECT 1478500 AS app_id, 2 AS category_id, 49 AS top_rank UNION ALL
  SELECT 22380 AS app_id, 2 AS category_id, 50 AS top_rank UNION ALL
  SELECT 266410 AS app_id, 3 AS category_id, 1 AS top_rank UNION ALL
  SELECT 4080220 AS app_id, 3 AS category_id, 2 AS top_rank UNION ALL
  SELECT 4078430 AS app_id, 3 AS category_id, 3 AS top_rank UNION ALL
  SELECT 1289670 AS app_id, 3 AS category_id, 4 AS top_rank UNION ALL
  SELECT 4356430 AS app_id, 3 AS category_id, 5 AS top_rank UNION ALL
  SELECT 3940610 AS app_id, 3 AS category_id, 6 AS top_rank UNION ALL
  SELECT 2483190 AS app_id, 3 AS category_id, 7 AS top_rank UNION ALL
  SELECT 4032350 AS app_id, 3 AS category_id, 8 AS top_rank UNION ALL
  SELECT 518790 AS app_id, 3 AS category_id, 9 AS top_rank UNION ALL
  SELECT 5037200 AS app_id, 3 AS category_id, 10 AS top_rank UNION ALL
  SELECT 2929250 AS app_id, 3 AS category_id, 11 AS top_rank UNION ALL
  SELECT 2399420 AS app_id, 3 AS category_id, 12 AS top_rank UNION ALL
  SELECT 1551360 AS app_id, 3 AS category_id, 13 AS top_rank UNION ALL
  SELECT 244210 AS app_id, 3 AS category_id, 14 AS top_rank UNION ALL
  SELECT 1222680 AS app_id, 3 AS category_id, 15 AS top_rank UNION ALL
  SELECT 3059520 AS app_id, 3 AS category_id, 16 AS top_rank UNION ALL
  SELECT 431240 AS app_id, 3 AS category_id, 17 AS top_rank UNION ALL
  SELECT 3224770 AS app_id, 3 AS category_id, 18 AS top_rank UNION ALL
  SELECT 4530370 AS app_id, 3 AS category_id, 19 AS top_rank UNION ALL
  SELECT 805550 AS app_id, 3 AS category_id, 20 AS top_rank UNION ALL
  SELECT 2385530 AS app_id, 3 AS category_id, 21 AS top_rank UNION ALL
  SELECT 3188660 AS app_id, 3 AS category_id, 22 AS top_rank UNION ALL
  SELECT 3740090 AS app_id, 3 AS category_id, 23 AS top_rank UNION ALL
  SELECT 380600 AS app_id, 3 AS category_id, 24 AS top_rank UNION ALL
  SELECT 4069520 AS app_id, 3 AS category_id, 25 AS top_rank UNION ALL
  SELECT 620980 AS app_id, 3 AS category_id, 26 AS top_rank UNION ALL
  SELECT 2878600 AS app_id, 3 AS category_id, 27 AS top_rank UNION ALL
  SELECT 1846380 AS app_id, 3 AS category_id, 28 AS top_rank UNION ALL
  SELECT 2440510 AS app_id, 3 AS category_id, 29 AS top_rank UNION ALL
  SELECT 3727090 AS app_id, 3 AS category_id, 30 AS top_rank UNION ALL
  SELECT 2138720 AS app_id, 3 AS category_id, 31 AS top_rank UNION ALL
  SELECT 3917090 AS app_id, 3 AS category_id, 32 AS top_rank UNION ALL
  SELECT 1566200 AS app_id, 3 AS category_id, 33 AS top_rank UNION ALL
  SELECT 2545710 AS app_id, 3 AS category_id, 34 AS top_rank UNION ALL
  SELECT 2290180 AS app_id, 3 AS category_id, 35 AS top_rank UNION ALL
  SELECT 1665460 AS app_id, 3 AS category_id, 36 AS top_rank UNION ALL
  SELECT 1487210 AS app_id, 3 AS category_id, 37 AS top_rank UNION ALL
  SELECT 690790 AS app_id, 3 AS category_id, 38 AS top_rank UNION ALL
  SELECT 2395210 AS app_id, 3 AS category_id, 39 AS top_rank UNION ALL
  SELECT 2151290 AS app_id, 3 AS category_id, 40 AS top_rank UNION ALL
  SELECT 1292630 AS app_id, 3 AS category_id, 41 AS top_rank UNION ALL
  SELECT 1826420 AS app_id, 3 AS category_id, 42 AS top_rank UNION ALL
  SELECT 211500 AS app_id, 3 AS category_id, 43 AS top_rank UNION ALL
  SELECT 3058630 AS app_id, 3 AS category_id, 44 AS top_rank UNION ALL
  SELECT 4045750 AS app_id, 3 AS category_id, 45 AS top_rank UNION ALL
  SELECT 2482760 AS app_id, 3 AS category_id, 46 AS top_rank UNION ALL
  SELECT 410340 AS app_id, 3 AS category_id, 47 AS top_rank UNION ALL
  SELECT 1588550 AS app_id, 3 AS category_id, 48 AS top_rank UNION ALL
  SELECT 1205970 AS app_id, 3 AS category_id, 49 AS top_rank UNION ALL
  SELECT 4883590 AS app_id, 3 AS category_id, 50 AS top_rank UNION ALL
  SELECT 3321460 AS app_id, 4 AS category_id, 1 AS top_rank UNION ALL
  SELECT 3768760 AS app_id, 4 AS category_id, 2 AS top_rank UNION ALL
  SELECT 1289670 AS app_id, 4 AS category_id, 3 AS top_rank UNION ALL
  SELECT 2947440 AS app_id, 4 AS category_id, 4 AS top_rank UNION ALL
  SELECT 3751260 AS app_id, 4 AS category_id, 5 AS top_rank UNION ALL
  SELECT 2183900 AS app_id, 4 AS category_id, 6 AS top_rank UNION ALL
  SELECT 1771300 AS app_id, 4 AS category_id, 7 AS top_rank UNION ALL
  SELECT 2215430 AS app_id, 4 AS category_id, 8 AS top_rank UNION ALL
  SELECT 2909400 AS app_id, 4 AS category_id, 9 AS top_rank UNION ALL
  SELECT 3564740 AS app_id, 4 AS category_id, 10 AS top_rank UNION ALL
  SELECT 2623190 AS app_id, 4 AS category_id, 11 AS top_rank UNION ALL
  SELECT 1799840 AS app_id, 4 AS category_id, 12 AS top_rank UNION ALL
  SELECT 1716740 AS app_id, 4 AS category_id, 13 AS top_rank UNION ALL
  SELECT 2651280 AS app_id, 4 AS category_id, 14 AS top_rank UNION ALL
  SELECT 2668510 AS app_id, 4 AS category_id, 15 AS top_rank UNION ALL
  SELECT 990080 AS app_id, 4 AS category_id, 16 AS top_rank UNION ALL
  SELECT 1462040 AS app_id, 4 AS category_id, 17 AS top_rank UNION ALL
  SELECT 2001120 AS app_id, 4 AS category_id, 18 AS top_rank UNION ALL
  SELECT 3280350 AS app_id, 4 AS category_id, 19 AS top_rank UNION ALL
  SELECT 1817070 AS app_id, 4 AS category_id, 20 AS top_rank UNION ALL
  SELECT 2124490 AS app_id, 4 AS category_id, 21 AS top_rank UNION ALL
  SELECT 2531310 AS app_id, 4 AS category_id, 22 AS top_rank UNION ALL
  SELECT 2322010 AS app_id, 4 AS category_id, 23 AS top_rank UNION ALL
  SELECT 3489700 AS app_id, 4 AS category_id, 24 AS top_rank UNION ALL
  SELECT 1888930 AS app_id, 4 AS category_id, 25 AS top_rank UNION ALL
  SELECT 2486820 AS app_id, 4 AS category_id, 26 AS top_rank UNION ALL
  SELECT 3669870 AS app_id, 4 AS category_id, 27 AS top_rank UNION ALL
  SELECT 4162040 AS app_id, 4 AS category_id, 28 AS top_rank UNION ALL
  SELECT 582660 AS app_id, 4 AS category_id, 29 AS top_rank UNION ALL
  SELECT 1285190 AS app_id, 4 AS category_id, 30 AS top_rank UNION ALL
  SELECT 2215200 AS app_id, 4 AS category_id, 31 AS top_rank UNION ALL
  SELECT 1693980 AS app_id, 4 AS category_id, 32 AS top_rank UNION ALL
  SELECT 2420110 AS app_id, 4 AS category_id, 33 AS top_rank UNION ALL
  SELECT 1259420 AS app_id, 4 AS category_id, 34 AS top_rank UNION ALL
  SELECT 1426210 AS app_id, 4 AS category_id, 35 AS top_rank UNION ALL
  SELECT 35140 AS app_id, 4 AS category_id, 36 AS top_rank UNION ALL
  SELECT 1817190 AS app_id, 4 AS category_id, 37 AS top_rank UNION ALL
  SELECT 5189950 AS app_id, 4 AS category_id, 38 AS top_rank UNION ALL
  SELECT 2677660 AS app_id, 4 AS category_id, 39 AS top_rank UNION ALL
  SELECT 2124120 AS app_id, 4 AS category_id, 40 AS top_rank UNION ALL
  SELECT 2842040 AS app_id, 4 AS category_id, 41 AS top_rank UNION ALL
  SELECT 4732690 AS app_id, 4 AS category_id, 42 AS top_rank UNION ALL
  SELECT 1636440 AS app_id, 4 AS category_id, 43 AS top_rank UNION ALL
  SELECT 934700 AS app_id, 4 AS category_id, 44 AS top_rank UNION ALL
  SELECT 2417610 AS app_id, 4 AS category_id, 45 AS top_rank UNION ALL
  SELECT 1659420 AS app_id, 4 AS category_id, 46 AS top_rank UNION ALL
  SELECT 2769570 AS app_id, 4 AS category_id, 47 AS top_rank UNION ALL
  SELECT 1774580 AS app_id, 4 AS category_id, 48 AS top_rank UNION ALL
  SELECT 2054970 AS app_id, 4 AS category_id, 49 AS top_rank UNION ALL
  SELECT 1895880 AS app_id, 4 AS category_id, 50 AS top_rank UNION ALL
  SELECT 2868840 AS app_id, 5 AS category_id, 1 AS top_rank UNION ALL
  SELECT 3784030 AS app_id, 5 AS category_id, 2 AS top_rank UNION ALL
  SELECT 2379780 AS app_id, 5 AS category_id, 3 AS top_rank UNION ALL
  SELECT 3856460 AS app_id, 5 AS category_id, 4 AS top_rank UNION ALL
  SELECT 4066520 AS app_id, 5 AS category_id, 5 AS top_rank UNION ALL
  SELECT 1557740 AS app_id, 5 AS category_id, 6 AS top_rank UNION ALL
  SELECT 2784470 AS app_id, 5 AS category_id, 7 AS top_rank UNION ALL
  SELECT 3917700 AS app_id, 5 AS category_id, 8 AS top_rank UNION ALL
  SELECT 2289750 AS app_id, 5 AS category_id, 9 AS top_rank UNION ALL
  SELECT 4075620 AS app_id, 5 AS category_id, 10 AS top_rank UNION ALL
  SELECT 3265700 AS app_id, 5 AS category_id, 11 AS top_rank UNION ALL
  SELECT 2097570 AS app_id, 5 AS category_id, 12 AS top_rank UNION ALL
  SELECT 2742830 AS app_id, 5 AS category_id, 13 AS top_rank UNION ALL
  SELECT 646570 AS app_id, 5 AS category_id, 14 AS top_rank UNION ALL
  SELECT 2026820 AS app_id, 5 AS category_id, 15 AS top_rank UNION ALL
  SELECT 1385380 AS app_id, 5 AS category_id, 16 AS top_rank UNION ALL
  SELECT 2738490 AS app_id, 5 AS category_id, 17 AS top_rank UNION ALL
  SELECT 2483700 AS app_id, 5 AS category_id, 18 AS top_rank UNION ALL
  SELECT 2824490 AS app_id, 5 AS category_id, 19 AS top_rank UNION ALL
  SELECT 3509230 AS app_id, 5 AS category_id, 20 AS top_rank UNION ALL
  SELECT 3219010 AS app_id, 5 AS category_id, 21 AS top_rank UNION ALL
  SELECT 1265820 AS app_id, 5 AS category_id, 22 AS top_rank UNION ALL
  SELECT 2789810 AS app_id, 5 AS category_id, 23 AS top_rank UNION ALL
  SELECT 1076200 AS app_id, 5 AS category_id, 24 AS top_rank UNION ALL
  SELECT 2459550 AS app_id, 5 AS category_id, 25 AS top_rank UNION ALL
  SELECT 4268590 AS app_id, 5 AS category_id, 26 AS top_rank UNION ALL
  SELECT 3435260 AS app_id, 5 AS category_id, 27 AS top_rank UNION ALL
  SELECT 2356780 AS app_id, 5 AS category_id, 28 AS top_rank UNION ALL
  SELECT 4966990 AS app_id, 5 AS category_id, 29 AS top_rank UNION ALL
  SELECT 2870340 AS app_id, 5 AS category_id, 30 AS top_rank UNION ALL
  SELECT 3636060 AS app_id, 5 AS category_id, 31 AS top_rank UNION ALL
  SELECT 1879270 AS app_id, 5 AS category_id, 32 AS top_rank UNION ALL
  SELECT 2118810 AS app_id, 5 AS category_id, 33 AS top_rank UNION ALL
  SELECT 3205380 AS app_id, 5 AS category_id, 34 AS top_rank UNION ALL
  SELECT 3634710 AS app_id, 5 AS category_id, 35 AS top_rank UNION ALL
  SELECT 4150860 AS app_id, 5 AS category_id, 36 AS top_rank UNION ALL
  SELECT 2427700 AS app_id, 5 AS category_id, 37 AS top_rank UNION ALL
  SELECT 3100370 AS app_id, 5 AS category_id, 38 AS top_rank UNION ALL
  SELECT 3057670 AS app_id, 5 AS category_id, 39 AS top_rank UNION ALL
  SELECT 2174510 AS app_id, 5 AS category_id, 40 AS top_rank UNION ALL
  SELECT 4555040 AS app_id, 5 AS category_id, 41 AS top_rank UNION ALL
  SELECT 3734290 AS app_id, 5 AS category_id, 42 AS top_rank UNION ALL
  SELECT 456670 AS app_id, 5 AS category_id, 43 AS top_rank UNION ALL
  SELECT 1201830 AS app_id, 5 AS category_id, 44 AS top_rank UNION ALL
  SELECT 1404850 AS app_id, 5 AS category_id, 45 AS top_rank UNION ALL
  SELECT 2427450 AS app_id, 5 AS category_id, 46 AS top_rank UNION ALL
  SELECT 1970580 AS app_id, 5 AS category_id, 47 AS top_rank UNION ALL
  SELECT 3749130 AS app_id, 5 AS category_id, 48 AS top_rank UNION ALL
  SELECT 4679490 AS app_id, 5 AS category_id, 49 AS top_rank UNION ALL
  SELECT 2084000 AS app_id, 5 AS category_id, 50 AS top_rank UNION ALL
  SELECT 1091500 AS app_id, 6 AS category_id, 1 AS top_rank UNION ALL
  SELECT 3393110 AS app_id, 6 AS category_id, 2 AS top_rank UNION ALL
  SELECT 1174180 AS app_id, 6 AS category_id, 3 AS top_rank UNION ALL
  SELECT 438100 AS app_id, 6 AS category_id, 4 AS top_rank UNION ALL
  SELECT 1151340 AS app_id, 6 AS category_id, 5 AS top_rank UNION ALL
  SELECT 3240220 AS app_id, 6 AS category_id, 6 AS top_rank UNION ALL
  SELECT 306130 AS app_id, 6 AS category_id, 7 AS top_rank UNION ALL
  SELECT 4262460 AS app_id, 6 AS category_id, 8 AS top_rank UNION ALL
  SELECT 3321460 AS app_id, 6 AS category_id, 9 AS top_rank UNION ALL
  SELECT 4080220 AS app_id, 6 AS category_id, 10 AS top_rank UNION ALL
  SELECT 4126040 AS app_id, 6 AS category_id, 11 AS top_rank UNION ALL
  SELECT 3751260 AS app_id, 6 AS category_id, 12 AS top_rank UNION ALL
  SELECT 1085660 AS app_id, 6 AS category_id, 13 AS top_rank UNION ALL
  SELECT 1771300 AS app_id, 6 AS category_id, 14 AS top_rank UNION ALL
  SELECT 2215430 AS app_id, 6 AS category_id, 15 AS top_rank UNION ALL
  SELECT 2483190 AS app_id, 6 AS category_id, 16 AS top_rank UNION ALL
  SELECT 5335510 AS app_id, 6 AS category_id, 17 AS top_rank UNION ALL
  SELECT 2909400 AS app_id, 6 AS category_id, 18 AS top_rank UNION ALL
  SELECT 39210 AS app_id, 6 AS category_id, 19 AS top_rank UNION ALL
  SELECT 394360 AS app_id, 6 AS category_id, 20 AS top_rank UNION ALL
  SELECT 1867240 AS app_id, 6 AS category_id, 21 AS top_rank UNION ALL
  SELECT 3010850 AS app_id, 6 AS category_id, 22 AS top_rank UNION ALL
  SELECT 3564740 AS app_id, 6 AS category_id, 23 AS top_rank UNION ALL
  SELECT 2623190 AS app_id, 6 AS category_id, 24 AS top_rank UNION ALL
  SELECT 1286830 AS app_id, 6 AS category_id, 25 AS top_rank UNION ALL
  SELECT 553850 AS app_id, 6 AS category_id, 26 AS top_rank UNION ALL
  SELECT 294100 AS app_id, 6 AS category_id, 27 AS top_rank UNION ALL
  SELECT 1716740 AS app_id, 6 AS category_id, 28 AS top_rank UNION ALL
  SELECT 2537590 AS app_id, 6 AS category_id, 29 AS top_rank UNION ALL
  SELECT 489830 AS app_id, 6 AS category_id, 30 AS top_rank UNION ALL
  SELECT 518790 AS app_id, 6 AS category_id, 31 AS top_rank UNION ALL
  SELECT 2651280 AS app_id, 6 AS category_id, 32 AS top_rank UNION ALL
  SELECT 1203620 AS app_id, 6 AS category_id, 33 AS top_rank UNION ALL
  SELECT 1808500 AS app_id, 6 AS category_id, 34 AS top_rank UNION ALL
  SELECT 2668510 AS app_id, 6 AS category_id, 35 AS top_rank UNION ALL
  SELECT 1245620 AS app_id, 6 AS category_id, 36 AS top_rank UNION ALL
  SELECT 1962663 AS app_id, 6 AS category_id, 37 AS top_rank UNION ALL
  SELECT 990080 AS app_id, 6 AS category_id, 38 AS top_rank UNION ALL
  SELECT 3280350 AS app_id, 6 AS category_id, 39 AS top_rank UNION ALL
  SELECT 1817070 AS app_id, 6 AS category_id, 40 AS top_rank UNION ALL
  SELECT 374320 AS app_id, 6 AS category_id, 41 AS top_rank UNION ALL
  SELECT 377160 AS app_id, 6 AS category_id, 42 AS top_rank UNION ALL
  SELECT 1172710 AS app_id, 6 AS category_id, 43 AS top_rank UNION ALL
  SELECT 252490 AS app_id, 6 AS category_id, 44 AS top_rank UNION ALL
  SELECT 2661300 AS app_id, 6 AS category_id, 45 AS top_rank UNION ALL
  SELECT 2322010 AS app_id, 6 AS category_id, 46 AS top_rank UNION ALL
  SELECT 2139460 AS app_id, 6 AS category_id, 47 AS top_rank UNION ALL
  SELECT 1593500 AS app_id, 6 AS category_id, 48 AS top_rank UNION ALL
  SELECT 3669870 AS app_id, 6 AS category_id, 49 AS top_rank UNION ALL
  SELECT 292030 AS app_id, 6 AS category_id, 50 AS top_rank
) v;

-- 自检
SELECT (SELECT COUNT(*) FROM dim_category) AS 品类, (SELECT COUNT(*) FROM dim_game) AS 游戏, (SELECT COUNT(*) FROM bridge_game_category) AS 关系;
