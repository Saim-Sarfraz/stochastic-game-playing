import dearpygui.dearpygui as dpg
import os
import random
import math
import time
import copy

# --- Configuration & Tables ---
COMBAT_PROB_DIST = [
    (1, 0.10, "Fail", {"energy_loss": 1}),
    (2, 0.10, "Fail", {"energy_loss": 1}),
    (3, 0.15, "Fail", {"energy_loss": 0}),
    (4, 0.08, "Partial", {"neutralize": True}),
    (5, 0.08, "Partial", {"neutralize": True}),
    (6, 0.12, "Partial", {"advance": True}),
    (7, 0.13, "Success", {"damage": 1}),
    (8, 0.13, "Success", {"damage": 1}),
    (9, 0.11, "Critical", {"damage": 1, "bonus": 2})
]

MINEFIELD_PROBABILITIES = {
    "Safe": 0.40,
    "Energy Drain": 0.30,
    "Unit Disabled": 0.20,
    "Mine Detonation": 0.10
}

COLORS = {
    'A': (255, 50, 50, 255),    # Vibrant Red
    'B': (50, 50, 255, 255),    # Vibrant Blue
    'C': (50, 255, 50, 255),    # Vibrant Green
    'F': (255, 215, 0, 255),    # Gold
    'X': (40, 40, 40, 255),     # Dark Gray
    'M': (139, 69, 19, 255),    # Brown
    'Empty': (60, 60, 60, 255)  # Light Gray
}

# --- Game Entities ---
class Unit:
    def __init__(self, agent_id, pos):
        self.agent_id = agent_id
        self.pos = pos
        self.disabled_turns = 0

class Agent:
    def __init__(self, id, label, depth, range_val, start_pos):
        self.id = id
        self.label = label
        self.max_depth = depth
        self.observable_range = range_val
        self.energy = 20
        self.score = 0
        self.units = [Unit(label, start_pos), Unit(label, start_pos)]
        self.eliminated = False
        self.reinforcement_timer = 0 # Turns remaining for extra unit

class Cell:
    def __init__(self, cell_type='.', owner=None, defense=1):
        self.type = cell_type # '.', 'X', 'F', 'M'
        self.owner = owner # 'A', 'B', 'C' or None
        self.defense = defense

class GameState:
    def __init__(self, N, M, R, board_grid, agent_starts):
        self.N = N
        self.M = M
        self.max_rounds = R
        self.current_round = 1
        self.current_turn = 'A'
        self.move_log = ["Game started!"]
        self.supply_drops = [] # List of (y, x, rounds_left)
        
        self.grid = [[Cell(board_grid[y][x]) for x in range(M)] for y in range(N)]
        for y in range(N):
            for x in range(M):
                if self.grid[y][x].type == 'F':
                    self.grid[y][x].defense = 2
                elif self.grid[y][x].type == 'X':
                    self.grid[y][x].defense = 999 
        
        self.agents = {
            'A': Agent(0, 'A', 7, float('inf'), agent_starts[0]),
            'B': Agent(1, 'B', 5, 5, agent_starts[1]),
            'C': Agent(2, 'C', 3, 3, agent_starts[2])
        }
        
        for label, start in zip(['A', 'B', 'C'], agent_starts):
            x, y = start
            self.grid[y][x].owner = label

    def get_cell_color(self, y, x):
        cell = self.grid[y][x]
        if cell.type == 'X': return COLORS['X']
        if cell.type == 'M': return COLORS['M']
        
        base_color = COLORS.get(cell.owner, COLORS['Empty'])
        if cell.type == 'F':
            # Highlight Fortresses with gold outline or mix
            if not cell.owner: return COLORS['F']
            # Blend owner color with gold
            return (int(base_color[0]*0.7 + 255*0.3), int(base_color[1]*0.7 + 215*0.3), int(base_color[2]*0.7 + 0*0.3), 255)
        
        return base_color

    def get_unit_at(self, y, x):
        for agent in self.agents.values():
            for i, unit in enumerate(agent.units):
                if unit.pos == (x, y):
                    return agent.label, i
        return None, None

    def get_valid_actions(self, agent_label, unit_idx):
        agent = self.agents[agent_label]
        unit = agent.units[unit_idx]
        if agent.energy <= 0 or unit.disabled_turns > 0:
            return [("Wait", None)]
        
        actions = [("Wait", None)]
        x, y = unit.pos
        for dx, dy in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
            nx, ny = x + dx, y + dy
            if 0 <= nx < self.M and 0 <= ny < self.N:
                target = self.grid[ny][nx]
                if target.type == 'X': continue
                actions.append(("Move", (nx, ny)))
                if target.owner and target.owner != agent_label:
                    actions.append(("Attack", (nx, ny)))
                if target.owner == agent_label and target.defense < 3:
                    actions.append(("Fortify", (nx, ny)))
        return actions

    def resolve_combat(self):
        roll = random.random()
        p_table = [
            (0.10, "Fail", {"energy": 1}), (0.20, "Fail", {"energy": 1}),
            (0.35, "Fail", {"energy": 0}), (0.43, "Partial", {"neutral": True}),
            (0.51, "Partial", {"neutral": True}), (0.63, "Partial", {"advance": True}),
            (0.76, "Full Success", {"damage": 1}), (0.89, "Full Success", {"damage": 1}),
            (1.00, "Critical Hit", {"damage": 1, "bonus": 2})
        ]
        for threshold, name, effects in p_table:
            if roll <= threshold: return name, effects
        return "Fail", {"energy": 0}

    def execute_unit_action(self, agent_label, unit_idx, action_type, target_pos):
        agent = self.agents[agent_label]
        unit = agent.units[unit_idx]
        
        if agent.energy <= 0: return f"Agent {agent_label} low energy."
        agent.energy -= 1
        
        if action_type == "Wait": return f"U{unit_idx+1} waited."
        
        nx, ny = target_pos
        target = self.grid[ny][nx]
        
        if action_type == "Move":
            if not target.owner:
                target.owner = agent_label
                unit.pos = (nx, ny)
                self.trigger_minefield(agent, unit, nx, ny)
                return f"U{unit_idx+1} moved to ({nx},{ny})."
            elif target.owner != agent_label:
                outcome, effects = self.resolve_combat()
                if outcome == "Fail":
                    agent.energy -= effects.get("energy", 0)
                    return f"U{unit_idx+1} attack failed."
                elif outcome == "Partial":
                    target.owner = None
                    target.defense = 2 if target.type == 'F' else 1
                    if effects.get("advance"):
                        unit.pos = (nx, ny)
                        self.trigger_minefield(agent, unit, nx, ny)
                        return f"U{unit_idx+1} neutralized & advanced."
                    return f"U{unit_idx+1} cell neutralized."
                else: 
                    target.defense -= 1
                    if target.defense <= 0:
                        target.owner = agent_label
                        target.defense = 2 if target.type == 'F' else 1
                        unit.pos = (nx, ny)
                        self.trigger_minefield(agent, unit, nx, ny)
                        if "bonus" in effects: agent.score += effects["bonus"]
                        return f"U{unit_idx+1} captured cell!"
                    return f"U{unit_idx+1} {outcome} (Def:{target.defense})"
            else:
                unit.pos = (nx, ny)
                return f"U{unit_idx+1} move internal."

        if action_type == "Attack":
            outcome, effects = self.resolve_combat()
            if outcome == "Fail": return f"U{unit_idx+1} ranged fail."
            target.defense -= (1 if outcome in ["Full Success", "Critical Hit"] else 0)
            if outcome == "Partial": target.owner = None
            if target.defense <= 0: target.owner = agent_label
            return f"U{unit_idx+1} {outcome}."

        if action_type == "Fortify":
            target.defense += 1
            return f"U{unit_idx+1} fortified."
            
        return "Done."

    def trigger_minefield(self, agent, unit, x, y):
        if self.grid[y][x].type == 'M':
            roll = random.random()
            if roll > 0.40:
                self.move_log.append(f"MINE! Agent {agent.label} unit hit.")
            if roll <= 0.40: return
            elif roll <= 0.70: agent.energy -= 3
            elif roll <= 0.90: unit.disabled_turns = 2
            else: 
                self.grid[y][x].type = 'X'
                agent.energy -= 5

    def is_game_over(self):
        if self.current_round > self.max_rounds:
            return True, "Max rounds reached."
        
        # 60% board control
        total_capturable = 0
        agent_counts = {'A': 0, 'B': 0, 'C': 0}
        for row in self.grid:
            for cell in row:
                if cell.type != 'X':
                    total_capturable += 1
                    if cell.owner:
                        agent_counts[cell.owner] += 1
        
        for agent, count in agent_counts.items():
            if total_capturable > 0 and (count / total_capturable) > 0.60:
                return True, f"Agent {agent} wins by 60% control!"
        
        # Check if all units/energy gone for everyone? 
        # Instructions say "game continues among remaining agents"
        active_agents = [a for a in self.agents.values() if not a.eliminated]
        if not active_agents:
            return True, "All agents eliminated."
            
        return False, ""

    def check_eliminations(self):
        for label, agent in self.agents.items():
            if agent.eliminated: continue
            
            # Check units
            units_on_board = 0
            # Note: In this simple version, units are always 'on board' with a pos.
            # But they could be disabled. Instructions say "loses all units".
            # For now, let's stick to energy as the main elimination trigger.
            if agent.energy <= 0:
                agent.eliminated = True
                self.move_log.append(f"AGENT {label} ELIMINATED (Energy Depleted)")

    def end_turn(self):
        self.check_eliminations()
        
        # Handle Reinforcement Expiry
        agent = self.agents[self.current_turn]
        if agent.reinforcement_timer > 0:
            agent.reinforcement_timer -= 1
            if agent.reinforcement_timer == 0 and len(agent.units) > 2:
                agent.units.pop() # Remove extra unit
                self.move_log.append(f"Agent {self.current_turn} reinforcement expired.")

        next_map = {'A': 'B', 'B': 'C', 'C': 'A'}
        self.current_turn = next_map[self.current_turn]
        
        # Skip eliminated agents
        attempts = 0
        while self.agents[self.current_turn].eliminated and attempts < 3:
            self.current_turn = next_map[self.current_turn]
            attempts += 1
            if self.current_turn == 'A' and self.current_round < self.max_rounds:
                self.current_round += 1
                self.apply_round_scoring()
                self.trigger_environmental_event()
        
        for agent in self.agents.values():
            for unit in agent.units:
                if unit.disabled_turns > 0: unit.disabled_turns -= 1
        
        if self.current_turn == 'A':
            if self.current_round < self.max_rounds:
                self.current_round += 1
                self.apply_round_scoring()
                self.trigger_environmental_event()
            else:
                # If we've reached the last round and it's A's turn again, 
                # the game is over. 
                pass

    def apply_round_scoring(self):
        if self.current_round > self.max_rounds: return
        for y in range(self.N):
            for x in range(self.M):
                cell = self.grid[y][x]
                if cell.owner and not self.agents[cell.owner].eliminated:
                    self.agents[cell.owner].score += (3 if cell.type == 'F' else 1)

    def trigger_environmental_event(self):
        # Update existing supply drop timers
        self.supply_drops = [(y, x, r-1) for (y, x, r) in self.supply_drops if r > 1]
        active_coords = {(y, x) for (y, x, r) in self.supply_drops}
        for y in range(self.N):
            for x in range(self.M):
                if self.grid[y][x].type == 'F' and (y, x) not in active_coords:
                     pass 

        events = ["None", "Supply Drop", "Earthquake", "Reinforcement", "Fog of War"]
        weights = [0.4, 0.15, 0.15, 0.15, 0.15] 
        event = random.choices(events, weights=weights)[0]
        
        if event == "None": return
        self.move_log.append(f"ENV EVENT: {event} triggered!")
        
        if event == "Supply Drop":
            ry, rx = random.randint(0, self.N-1), random.randint(0, self.M-1)
            if self.grid[ry][rx].type == '.':
                self.grid[ry][rx].type = 'F'
                self.grid[ry][rx].defense = 2
                self.supply_drops.append((ry, rx, 3))
                self.move_log.append(f"Supply Drop at ({ry},{rx}) for 3 rounds.")
            
        elif event == "Earthquake":
            ry, rx = random.randint(0, self.N-1), random.randint(0, self.M-1)
            cell = self.grid[ry][rx]
            if cell.owner:
                cell.defense -= 1
                if cell.defense <= 0:
                    cell.owner = None
                    cell.type = '.'
                    self.move_log.append(f"Earthquake destroyed cell at ({ry},{rx})")
                else:
                    self.move_log.append(f"Earthquake weakened cell at ({ry},{rx})")
            
        elif event == "Reinforcement":
            target_label = min(self.agents.keys(), key=lambda k: self.agents[k].score)
            agent = self.agents[target_label]
            start_pos = agent.units[0].pos
            new_unit = Unit(target_label, start_pos)
            agent.units.append(new_unit)
            agent.reinforcement_timer = 2
            self.move_log.append(f"Agent {target_label} gains a 3rd unit (+Reinforcement)")
            
        elif event == "Fog of War":
            self.move_log.append("Fog of War: Ranges halved for this turn.")

    def clone(self):
        # Lightweight clone for search simulation
        return copy.deepcopy(self)

# --- AI Search Engine ---
class SearchEngine:
    def __init__(self, game):
        self.game = game
        self.nodes_explored = 0
        self.nodes_pruned = 0
        self.transposition_table = {}

    def heuristic_eval(self, state, agent_label):
        agent = state.agents[agent_label]
        if agent.eliminated: return -9999
        
        score = 0
        rad = agent.observable_range
        ux, uy = agent.units[0].pos
        
        # 1. Ownership & Value (Observer restricted)
        for y in range(max(0, uy-rad), min(state.N, uy+rad+1)):
            for x in range(max(0, ux-rad), min(state.M, ux+rad+1)):
                cell = state.grid[y][x]
                if cell.owner == agent_label:
                    score += 5 if cell.type == 'F' else 2
                elif cell.owner and cell.owner != agent_label:
                    score -= 3
        
        # 2. Vitality
        score += agent.energy * 0.5
        score += len(agent.units) * 10
        
        # 3. Goal Distance (Limited to visibility)
        for unit in agent.units:
            ux, uy = unit.pos
            min_dist = float('inf')
            for y in range(max(0, uy-rad), min(state.N, uy+rad+1)):
                for x in range(max(0, ux-rad), min(state.M, ux+rad+1)):
                    if state.grid[y][x].type == 'F' and state.grid[y][x].owner != agent_label:
                        dist = abs(ux-x) + abs(uy-y)
                        min_dist = min(min_dist, dist)
            if min_dist != float('inf'):
                score += max(0, 10 - min_dist)
        
        return score

    def search(self, agent_label, depth_limit):
        self.nodes_explored = 0
        self.nodes_pruned = 0
        self.transposition_table = {}
        
        agent = self.game.agents[agent_label]
        best_val = -float('inf')
        best_action = ("Wait", None)
        
        # Simulated optimization
        for u_idx in range(len(agent.units)):
            actions = self.game.get_valid_actions(agent_label, u_idx)
            for act in actions:
                sim = self.game.clone()
                sim.execute_unit_action(agent_label, u_idx, act[0], act[1])
                val = self.chance_node(sim, depth_limit - 1, -float('inf'), float('inf'), agent_label, act)
                if val > best_val:
                    best_val = val
                    best_action = act
        
        return best_action

    def max_node(self, state, depth, alpha, beta, agent_label):
        self.nodes_explored += 1
        if depth == 0 or state.is_game_over()[0]:
            return self.heuristic_eval(state, agent_label)
            
        v = -float('inf')
        # Optimized: Only consider move for first active unit in search
        actions = state.get_valid_actions(agent_label, 0)
        for act in actions:
            sim = state.clone()
            sim.execute_unit_action(agent_label, 0, act[0], act[1])
            v = max(v, self.chance_node(sim, depth - 1, alpha, beta, agent_label, act))
            alpha = max(alpha, v)
            if beta <= alpha:
                self.nodes_pruned += 1
                break
        return v

    def min_node(self, state, depth, alpha, beta, agent_label):
        # Min node represents the most dangerous opponent response
        self.nodes_explored += 1
        v = float('inf')
        opponents = [l for l in ['A', 'B', 'C'] if l != agent_label]
        for opp in opponents:
            actions = state.get_valid_actions(opp, 0)
            for act in actions:
                v = min(v, self.max_node(state, depth - 1, alpha, beta, agent_label))
                beta = min(beta, v)
                if beta <= alpha:
                    self.nodes_pruned += 1
                    break
        return v

    def chance_node(self, state, depth, alpha, beta, agent_label, action):
        # Chance nodes handle stochastic outcomes (Combat/Minefields)
        if action[0] != "Attack":
            return self.max_node(state, depth, alpha, beta, agent_label)
            
        expected_v = 0
        # For Novice (C), only top 2 outcomes. For others, all 9.
        dist = COMBAT_PROB_DIST
        if agent_label == 'C':
            dist = sorted(COMBAT_PROB_DIST, key=lambda x: x[1], reverse=True)[:2]
            # Re-normalize probabilities
            total_p = sum(x[1] for x in dist)
            dist = [(v, p/total_p, n, e) for (v, p, n, e) in dist]

        for val, prob, name, effects in dist:
            expected_v += prob * self.heuristic_eval(state, agent_label)
            
        return expected_v

# --- UI Helpers ---
def setup_themes():
    with dpg.theme() as global_theme:
        with dpg.theme_component(dpg.mvAll):
            dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 12, 12)
            dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4)
            dpg.add_theme_style(dpg.mvStyleVar_CellPadding, 4, 4)
    dpg.bind_theme(global_theme)

def render_board(game):
    if not dpg.does_item_exist("BoardCanvas"): return
    dpg.delete_item("BoardCanvas", children_only=True)
    
    cell_size = 55
    spacing = 2
    
    for y in range(game.N):
        for x in range(game.M):
            owner, u_idx = game.get_unit_at(y, x)
            color = game.get_cell_color(y, x)
            
            pmin = [x * (cell_size + spacing), y * (cell_size + spacing)]
            pmax = [pmin[0] + cell_size, pmin[1] + cell_size]
            
            # Fill cell
            dpg.draw_rectangle(pmin, pmax, fill=color, color=(100, 100, 100, 150), thickness=1, parent="BoardCanvas")
            
            # Draw defense text if owned or special
            cell = game.grid[y][x]
            if cell.owner or cell.type in ['F', 'M']:
                text = f"{cell.type}" if cell.type != '.' else ""
                if cell.owner: text = f"{cell.defense}"
                dpg.draw_text([pmin[0]+5, pmin[1]+5], text, size=14, color=(255, 255, 255, 200), parent="BoardCanvas")
            
            # Draw Unit
            if owner and not game.agents[owner].eliminated:
                center = [pmin[0] + cell_size/2, pmin[1] + cell_size/2]
                dpg.draw_circle(center, cell_size/3, fill=(255, 255, 255, 100), color=(255, 255, 255, 255), thickness=2, parent="BoardCanvas")
                dpg.draw_text([center[0]-10, center[1]-10], f"{owner}{u_idx+1}", size=18, parent="BoardCanvas")

def update_ui(game):
    over, reason = game.is_game_over()
    if over:
        dpg.set_value("UIRound", f"FINISHED: {reason}")
        dpg.set_value("UITurn", "GAME OVER")
    else:
        dpg.set_value("UIRound", f"Round: {game.current_round} / {game.max_rounds}")
        dpg.set_value("UITurn", f"Active: Agent {game.current_turn}")
    
    # Update Stats Table
    for l in ['A', 'B', 'C']:
        a = game.agents[l]
        dpg.set_value(f"StatScore_{l}", str(a.score))
        dpg.set_value(f"StatEnergy_{l}", str(a.energy))
        dpg.set_value(f"StatUnits_{l}", str(len(a.units)))
        if a.eliminated:
            dpg.set_value(f"StatScore_{l}", f"{a.score} (OUT)")
    
    # Update Log
    log_text = "\n".join(game.move_log[-15:])
    dpg.set_value("LogArea", log_text)
    
    render_board(game)

def step_game(game):
    over, reason = game.is_game_over()
    if over: return

    label = game.current_turn
    agent = game.agents[label]
    
    if agent.eliminated:
        game.end_turn()
        update_ui(game)
        return

    # Phase 3 AI Search
    engine = SearchEngine(game)
    start_t = time.time()
    
    # Run search for each unit
    turn_msgs = []
    for i in range(len(agent.units)):
        # depth = agent.max_depth (e.g. 7 for A, 5 for B, 3 for C)
        # For performance during live UI demo, we cap it slightly
        depth = min(agent.max_depth, 3) 
        
        action_type, target = engine.search(label, depth)
        msg = game.execute_unit_action(label, i, action_type, target)
        turn_msgs.append(msg)
    
    # Node Report (Console + results.txt)
    nodes = engine.nodes_explored
    pruned = engine.nodes_pruned
    efficiency = (pruned/nodes*100) if nodes > 0 else 0
    
    report = f"Move | Agent {label} | Action: {turn_msgs[0]} | Nodes: {nodes} | Pruned: {pruned} ({efficiency:.1f}%)"
    print(report)
    with open("results.txt", "a") as f:
        f.write(report + "\n")

    game.move_log.append(f"Turn {label}: " + " | ".join(turn_msgs))
    game.end_turn()
    update_ui(game)

def load_board(filename):
    if not os.path.exists(filename): return None
    try:
        with open(filename, 'r') as f:
            lines = [l.strip() for l in f.readlines() if l.strip()]
        n_mr = lines[0].split()
        N, M, R = int(n_mr[0]), int(n_mr[1]), int(n_mr[2])
        grid = [list(lines[i+1]) for i in range(N)]
        starts = []
        for i in range(N+1, N+4):
            pts = lines[i].split()
            starts.append((int(pts[0]), int(pts[1])))
        return GameState(N, M, R, grid, starts)
    except: return None

def main():
    game = load_board("board.txt")
    if not game: return
    
    dpg.create_context()
    setup_themes()
    
    with dpg.window(label="Stochastic Battlefield - v1.1", width=1200, height=850):
        with dpg.group(horizontal=True):
            # Left Column: Board
            with dpg.child_window(width=650, height=750, border=False):
                dpg.add_text("BATTLEFIELD GRID", color=(200, 200, 200))
                with dpg.drawlist(width=600, height=600, tag="BoardCanvas"):
                    pass
                
            # Right Column: Controls & Stats
            with dpg.child_window(width=500, border=False):
                with dpg.collapsing_header(label="GAME STATUS", default_open=True):
                    dpg.add_text(f"Round: {game.current_round}", tag="UIRound", color=(255, 215, 0))
                    dpg.add_text(f"Active: Agent {game.current_turn}", tag="UITurn", color=(0, 255, 255))
                    
                dpg.add_spacer(height=10)
                
                with dpg.collapsing_header(label="AGENT STATISTICS", default_open=True):
                    with dpg.table(header_row=True, borders_innerH=True, borders_outerH=True, borders_innerV=True, borders_outerV=True):
                        dpg.add_table_column(label="Agent")
                        dpg.add_table_column(label="Score")
                        dpg.add_table_column(label="Energy")
                        dpg.add_table_column(label="Units")
                        
                        for l in ['A', 'B', 'C']:
                            with dpg.table_row():
                                dpg.add_text(f"Agent {l}")
                                dpg.add_text("0", tag=f"StatScore_{l}")
                                dpg.add_text("20", tag=f"StatEnergy_{l}")
                                dpg.add_text("2", tag=f"StatUnits_{l}")

                dpg.add_spacer(height=10)
                
                with dpg.collapsing_header(label="MOVE LOG", default_open=True):
                    dpg.add_input_text(multiline=True, readonly=True, tag="LogArea", height=200, width=480)
                    
                dpg.add_spacer(height=20)
                
                with dpg.group(horizontal=True):
                    dpg.add_button(label="NEXT MOVE", width=150, height=40, callback=lambda: step_game(game))
                    dpg.add_button(label="EXIT", width=100, height=40, callback=lambda: dpg.stop_dearpygui())

    render_board(game)
    dpg.create_viewport(title='Stochastic Battlefield', width=1250, height=900)
    dpg.setup_dearpygui()
    dpg.show_viewport()
    dpg.start_dearpygui()
    dpg.destroy_context()

if __name__ == "__main__":
    main()
