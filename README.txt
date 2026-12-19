LAGUNA ROSA - PURCHASE OPTIMIZER
================================

A small Windows program that helps you spend your gold and materials in
Laguna Rosa as efficiently as possible. You copy a few numbers from the
game into it, and it tells you:

  - which building to hire employees in next (best payback first),
  - how to split ALL your current gold across buildings in one go,
  - which building to upgrade with your materials,
  - where to place your heroes (and which ones to move),
  - where to use your Commerce Books (Commerce Ability levels).

It does not touch the game in any way: it only does the maths for you.
The more real values you give it, the more accurate it gets.


CONTENTS
--------
  1. Installation
  2. The files in this folder
  3. First setup: enter your own values (about 15 minutes, once)
  4. Everyday use
  5. The screens in detail
  6. Tips and questions
  7. Troubleshooting


1. INSTALLATION
---------------
1. Install Python 3 (free) from https://www.python.org/downloads/
   During setup, tick "Add python.exe to PATH".
2. Unzip this folder anywhere you like (Desktop, Documents...).
   Keep the files together.
3. Double-click "Start Laguna Optimizer.bat".

If the window says Python was not found, install Python (step 1) and try
again. You can also start the program by double-clicking
"laguna_optimiseur.pyw" directly once Python is installed.


2. THE FILES IN THIS FOLDER
---------------------------
  Start Laguna Optimizer.bat   starts the program (use this one)
  laguna_optimiseur.pyw        the program itself
  README.txt                   this file

Created automatically next to the program after the first start:
  laguna_donnees.json          YOUR data (buildings, heroes, gold...).
                               Saved after every change. Copy this file
                               to keep a backup or move to another PC.
  laguna_journal_prix.jsonl    a log of predicted vs real prices
                               (only used to measure accuracy; optional).


3. FIRST SETUP: ENTER YOUR OWN VALUES
-------------------------------------
The program starts with example values from someone else's game.
Replace them with yours. Everything is saved automatically.

Typing numbers
  - You can type amounts the way the game shows them: 2.96B, 850M, 12.5K,
    1.2T. A comma also works as decimal separator (2,96B).
  - Gold amounts typed WITHOUT a letter use the "Default unit" chosen in
    the top bar (B by default): typing 34.5 means 34.5B.
    Choose "none" if you prefer to always type the letter.

Step 1 - Top bar (always visible)
  - Current gold, Materials, number of 1 min items and 1 h items,
    Spies income (/s).
  - "Default increase (%)": how much the Hire price rises per purchase
    when the program has no history yet for a building. Leave 8 unless
    you know better; it is replaced by learned values over time.

Step 2 - "Buildings" tab, "Shared bonuses" box
  These bonuses are the same for many buildings, so you enter them once:
  - Crewmate Commerce Ability (/s), Fish Farm (%), Fishing Boost (%).
  - Alliance Boost (%) for each class (Muses, Keepers, Brawlers,
    Analysts, Mavericks).
  Press Enter (or click elsewhere) to validate a box.

Step 3 - "Buildings" tab, each building
  Double-click a building (or "Add a building") and copy from the game:
  - Income per employee, current employees, max employees,
  - the Hire x10 price,
  - current level bonus (%), next level bonus (%), upgrade cost
    (materials),
  - Trophy Boost (% and /s) and Fishing Boost (/s) if the building has
    them.
  At the bottom, type the income the game shows for this building in
  "Income shown in game": the program compares it with its own result.
  "OK" means everything matches. If not, it lists each bonus so you can
  find which one differs (usually a hero or a companion value).

Step 4 - "Heroes" tab
  Click "Add a hero" (or double-click an existing one) and enter:
  - name, rarity (UR/SSR/SR/R/N), class, level,
  - Commerce Ability % and its target (a class, "Any", or a building),
  - Effect 1 (unlocked at level 50) and Effect 2 (level 200) with their
    targets,
  - the building where the hero currently works.
  The heroes' bonuses are added up automatically as "Crewmates" for each
  building.

Step 5 - "Companions" tab
  Add each companion with the 5 values shown under
  "Companion's Abilities" in the game. The icons are:
      quill  = Keepers        book = Analysts      swords = Brawlers
      masks  = Mavericks      lips = Muses
  The Companions bonus of a class is the sum over all your companions.
  This is more precise than the rounded value the game shows ("1.26K%").

  A few companions also reduce the hiring costs of one class through
  their Bond ("Buddy Discount"): Talmirra (Muses), Greta (Brawlers) and
  Shaya (Keepers). Choose the current bond level in their window. The
  program then asks if the discount just changed in the game:
  - No (first setup): the prices you copied already include it.
  - Yes (the bond just went up): the Hire prices of that class are
    recalculated; check them in the game.

When you are done, the "Total income" in the top bar should be very close
to the total income shown in the game.


4. EVERYDAY USE
---------------
Open the "What to do?" tab. It always shows the next best action.

Buying employees, one purchase at a time
  1. The "Next hire" box shows the best building to buy in.
  2. Buy x10 in the game, then click "I bought it (10 employees)".
  3. The program predicts the new Hire price. Check it in the game and
     confirm it (or type the real price) in the small box that appears.
     Every confirmed price makes future predictions more accurate.

Buying with all your gold at once ("Spend all" mode)
  1. Tick "'Spend all' mode: use all my current gold at once".
  2. The program lists how many x10 purchases to make in each building.
  3. Buy them in the game, then click "I bought everything".
  4. A window asks for the employee count shown in game for each
     building. If you ran out of gold early, or clicked once too often,
     just type what the game shows: the program adapts. You can also type
     the gold left.
  5. Check the new Hire prices as above.
  "Recalculate with my current gold" refreshes the list after your gold
  has grown.

Items and contracts
  - "I used one 1 h item" / "I used one 1 min item": removes one item
    from your stock and adds the gold it gave you.
  - "Contracts used": for contracts that hire workers in random
    buildings. Enter how many you used and the new employee count of the
    buildings that changed.

Upgrading a building with materials
  1. The "Upgrade (materials)" box shows the best upgrade and what it
     earns per material.
  2. Upgrade in the game, then click "I upgraded".
  3. A window asks for what the game now shows: next level bonus, upgrade
     cost and max employees. It is pre-filled with what another building
     showed at the same level (or with a default rule the first time).
     Correct if needed and confirm.

Heroes
  In the "Heroes" tab, yellow rows are heroes the program advises to move,
  with the target building after the arrow. A hero may be moved to a
  slightly worse place to free a slot for a better hero: the total always
  goes up. Do the moves in the game, then click "Move all as advised" (or
  select rows and click "Move selection").

Commerce Books
  In the "Heroes" tab, click "Commerce Books". Enter your available books
  and each hero's Commerce Ability level (e.g. "Head for Business IV
  19/300" -> 19). The heroes are listed like in the game (rarity, then
  level). Green rows show who should get books and how many levels
  ("+2 lv -> 14"). After spending them in the game, click
  "I spent the books as advised".

Made a mistake?
  "Undo last action" (top bar) cancels the last change. You can undo
  many steps.


5. THE SCREENS IN DETAIL
------------------------
Top bar
  - Live gold (estimated): when ticked, your gold grows in real time
    with your income, so you don't have to retype it all the time.
  - Mini window: a small always-on-top window with the next action, to
    keep next to the game.
  - Total income and the gold value of 1 min / 1 h items.

"What to do?" tab
  - Next hire: best purchase, or the "Spend all" list.
  - Upgrade (materials): best upgrade, and how many materials are missing.
  - Upcoming purchases: the next purchases in order, with price, gain,
    payback time (days to earn the price back) and whether your current
    gold or your items can pay for them.

"Buildings" tab
  - Shared bonuses, then one row per building: employees, Hire price,
    predicted price rise per purchase, income, gain of the next hire,
    payback and upgrade value.
  - "(est.)" next to a price means it was predicted by the program and
    not yet checked in game.
  - Click a column header to sort, click again to reverse.

"Heroes" tab
  - All heroes with their bonuses, current building and earnings, and the
    advised building. The line under the table shows the slots used in
    each building (a building gets more hero slots at 50, 200, 800 and
    5000 employees).

"Companions" tab
  - All companions with their 5 class values and the resulting
    Companions bonus per class.


6. TIPS AND QUESTIONS
---------------------
How does the program predict prices?
  The Hire price does not rise smoothly: it goes up by steps that depend
  on the number of employees. The program learns these steps from every
  price you confirm, in all buildings, and uses them for its predictions.
  Confirming real prices regularly keeps it accurate.

The computed income is a bit different from the game.
  The game rounds what it displays, so a gap of about 0.1 % is normal.
  For a bigger gap, open the building, type the income shown in game and
  read the comparison: it lists every bonus so you can spot the wrong
  one. Most often a hero's Commerce Ability or a companion value is out
  of date.

Something changed in the game (new hero level, new alliance boost...).
  Just update it in the program: everything is recalculated at once.

Can I enter buildings, heroes or companions I have not unlocked yet?
  Yes. Tick "Locked" in their window: they stay in the lists (greyed,
  with a lock) but are ignored in every calculation. Untick it the day
  you unlock them in the game.
  All buildings, heroes and companions known so far are already in the
  lists,
  locked: when you unlock one, open it, untick "Locked" and enter its
  values.

Can I share my data?
  Your data is in "laguna_donnees.json". Send that file along with the
  program if someone should start from your values; otherwise do not
  include it.


7. TROUBLESHOOTING
------------------
- Nothing happens when starting: install Python (section 1) and make
  sure "Add python.exe to PATH" was ticked, then restart the PC.
- A box turns red: the value is not a valid number. Fix it and press
  Enter.
- Wrong values after a mistake: use "Undo last action".
- To start over from the example values, close the program and delete
  (or rename) "laguna_donnees.json".
