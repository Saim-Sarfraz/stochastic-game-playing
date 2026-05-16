# pyrefly: ignore [missing-import]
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
ENABLE_CHANCE_EVENTS = True
ENABLE_PRUNING = True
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
        # Stats tracking for 6.2 summary
        self.stats = {
            'A': {'explored': 0, 'pruned': 0},
            'B': {'explored': 0, 'pruned': 0},
            'C': {'explored': 0, 'pruned': 0}
        }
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

    def resolve_combat(self, roll=None):
        if roll is None: roll = random.random()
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

    def execute_unit_action(self, agent_label, unit_idx, action_type, target_pos, roll=None):
        agent = self.agents[agent_label]
        if unit_idx >= len(agent.units): return "Unit lost."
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
                self.trigger_minefield(agent, unit, nx, ny, roll=roll)
                return f"U{unit_idx+1} moved to ({nx},{ny})."
            elif target.owner != agent_label:
                outcome, effects = self.resolve_combat(roll=roll)
                if outcome == "Fail":
                    agent.energy -= effects.get("energy", 0)
                    return f"U{unit_idx+1} attack failed."
                elif outcome == "Partial":
                    target.owner = None
                    target.defense = 2 if target.type == 'F' else 1
                    if effects.get("advance"):
                        unit.pos = (nx, ny)
                        self.trigger_minefield(agent, unit, nx, ny, roll=roll)
                        return f"U{unit_idx+1} neutralized & advanced."
                    return f"U{unit_idx+1} cell neutralized."
                else: 
                    target.defense -= 1
                    if target.defense <= 0:
                        target.owner = agent_label
                        target.defense = 2 if target.type == 'F' else 1
                        unit.pos = (nx, ny)
                        self.trigger_minefield(agent, unit, nx, ny, roll=roll)
                        if "bonus" in effects: agent.score += effects["bonus"]
                        return f"U{unit_idx+1} captured cell!"
                    return f"U{unit_idx+1} {outcome} (Def:{target.defense})"
            else:
                unit.pos = (nx, ny)
                return f"U{unit_idx+1} move internal."

        if action_type == "Attack":
            outcome, effects = self.resolve_combat(roll=roll)
            if outcome == "Fail": return f"U{unit_idx+1} ranged fail."
            target.defense -= (1 if outcome in ["Full Success", "Critical Hit"] else 0)
            if outcome == "Partial": target.owner = None
            if target.defense <= 0: target.owner = agent_label
            return f"U{unit_idx+1} {outcome}."

        if action_type == "Fortify":
            target.defense += 1
            return f"U{unit_idx+1} fortified."
            
        return "Done."

    def trigger_minefield(self, agent, unit, x, y, roll=None):
        if self.grid[y][x].type == 'M':
            if roll is None: roll = random.random()
            if roll <= 0.40: return
            elif roll <= 0.70: agent.energy -= 3
            elif roll <= 0.90: unit.disabled_turns = 2
            else: 
                self.grid[y][x].type = 'X'
                agent.energy -= 5

    def is_game_over(self):
        if self.current_round > self.max_rounds:
            return True, "Max rounds reached."
        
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
        
        active_agents = [a for a in self.agents.values() if not a.eliminated]
        if not active_agents:
            return True, "All agents eliminated."
            
        return False, ""

    def check_eliminations(self):
        for label, agent in self.agents.items():
            if agent.eliminated: continue
            if agent.energy <= 0:
                agent.eliminated = True
                self.move_log.append(f"AGENT {label} ELIMINATED (Energy Depleted)")

    def end_turn(self):
        self.check_eliminations()
        
        agent = self.agents[self.current_turn]
        if agent.reinforcement_timer > 0:
            agent.reinforcement_timer -= 1
            if agent.reinforcement_timer == 0 and len(agent.units) > 2:
                agent.units.pop()
                self.move_log.append(f"Agent {self.current_turn} reinforcement expired.")

        next_map = {'A': 'B', 'B': 'C', 'C': 'A'}
        self.current_turn = next_map[self.current_turn]
        
        while self.agents[self.current_turn].eliminated:
            if all(a.eliminated for a in self.agents.values()): break
            if self.current_turn == 'C': 
                self.start_new_round()
            self.current_turn = next_map[self.current_turn]
        
        if self.current_turn == 'A':
            self.start_new_round()

        for agent in self.agents.values():
            for unit in agent.units:
                if unit.disabled_turns > 0: unit.disabled_turns -= 1

    def start_new_round(self):
        if self.current_round < self.max_rounds:
            self.current_round += 1
            self.apply_round_scoring()
            self.trigger_environmental_event()

    def apply_round_scoring(self):
        for y in range(self.N):
            for x in range(self.M):
                cell = self.grid[y][x]
                if cell.owner and not self.agents[cell.owner].eliminated:
                    self.agents[cell.owner].score += (3 if cell.type == 'F' else 1)

    def trigger_environmental_event(self):
        new_supply_drops = []
        for (y, x, r) in self.supply_drops:
            if r > 1:
                new_supply_drops.append((y, x, r - 1))
            else:
                if self.grid[y][x].type == 'F':
                    self.grid[y][x].type = '.'
                    self.grid[y][x].owner = None
                    self.grid[y][x].defense = 1
        self.supply_drops = new_supply_drops

        events = ["Supply Drop", "Earthquake", "Reinforcement", "Fog of War"]
        event = random.choice(events)
        self.move_log.append(f"ENV EVENT: {event} triggered!")
        
        if event == "Supply Drop":
            empty_cells = [(y, x) for y in range(self.N) for x in range(self.M) 
                           if self.grid[y][x].type == '.' and self.grid[y][x].owner is None]
            if empty_cells:
                ry, rx = random.choice(empty_cells)
                self.grid[ry][rx].type = 'F'
                self.grid[ry][rx].defense = 2
                self.supply_drops.append((ry, rx, 3))
            
        elif event == "Earthquake":
            ry, rx = random.randint(0, self.N-1), random.randint(0, self.M-1)
            cell = self.grid[ry][rx]
            if cell.owner:
                cell.defense -= 1
                if cell.defense <= 0:
                    cell.owner = None
                    cell.type = '.'
            
        elif event == "Reinforcement":
            target_label = min(self.agents.keys(), key=lambda k: self.agents[k].score)
            agent = self.agents[target_label]
            if agent.units:
                new_unit = Unit(target_label, agent.units[0].pos)
                agent.units.append(new_unit)
                agent.reinforcement_timer = 2

    def clone(self):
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
        if not agent.units: return -9999
        
        score = 0
        rad = agent.observable_range
        ux = sum(u.pos[0] for u in agent.units) / len(agent.units)
        uy = sum(u.pos[1] for u in agent.units) / len(agent.units)
        
        if math.isinf(rad):
            y_start, y_end = 0, state.N
            x_start, x_end = 0, state.M
        else:
            y_start, y_end = max(0, int(uy-rad)), min(state.N, int(uy+rad+1))
            x_start, x_end = max(0, int(ux-rad)), min(state.M, int(ux+rad+1))

        for y in range(y_start, y_end):
            for x in range(x_start, x_end):
                cell = state.grid[y][x]
                if cell.owner == agent_label:
                    score += 5 if cell.type == 'F' else 2
                elif cell.owner:
                    score -= 3
        
        score += agent.energy * 0.5
        score += len(agent.units) * 10
        
        for unit in agent.units:
            min_dist = float('inf')
            for y in range(y_start, y_end):
                for x in range(x_start, x_end):
                    target = state.grid[y][x]
                    if target.type == 'F' and target.owner != agent_label:
                        dist = abs(unit.pos[0]-x) + abs(unit.pos[1]-y)
                        min_dist = min(min_dist, dist)
            if min_dist != float('inf'):
                score += max(0, 10 - min_dist)
        return score

    def search(self, agent_label, u_idx, depth_limit):
        self.nodes_explored, self.nodes_pruned = 0, 0
        self.transposition_table = {}
        actions = self.game.get_valid_actions(agent_label, u_idx)
        if not actions: return ("Wait", None), self.heuristic_eval(self.game, agent_label)
        
        best_val, alpha, beta = -float('inf'), -float('inf'), float('inf')
        best_act = actions[0]
        for act in actions:
            val = self.chance_node(self.game, depth_limit - 1, alpha, beta, agent_label, u_idx, act)
            if val > best_val:
                best_val, best_act = val, act
            alpha = max(alpha, best_val)
        return best_act, best_val

    def get_search_node_value(self, state, depth, alpha, beta, original_agent):
        is_over, _ = state.is_game_over()
        if depth <= 0 or is_over: return self.heuristic_eval(state, original_agent)
            
        current_agent = state.current_turn
        state_key = None
        if original_agent == 'A':
            state_key = (current_agent, state.current_round, tuple(u.pos for a in state.agents.values() for u in a.units))
            if state_key in self.transposition_table: return self.transposition_table[state_key]

        if state.agents[current_agent].eliminated:
            sim = state.clone()
            sim.end_turn()
            val = self.get_search_node_value(sim, depth, alpha, beta, original_agent)
            if state_key: self.transposition_table[state_key] = val
            return val

        val = self.max_node(state, depth, alpha, beta, original_agent) if current_agent == original_agent else self.min_node(state, depth, alpha, beta, original_agent)
        if state_key: self.transposition_table[state_key] = val
        return val

    def max_node(self, state, depth, alpha, beta, original_agent):
        agent_label = state.current_turn
        units = state.agents[agent_label].units
        if not units:
            sim = state.clone()
            sim.end_turn()
            return self.get_search_node_value(sim, depth, alpha, beta, original_agent)
            
        v = -float('inf')
        for act in state.get_valid_actions(agent_label, 0):
            self.nodes_explored += 1
            val = self.chance_node(state, depth, alpha, beta, original_agent, 0, act)
            v = max(v, val)
            alpha = max(alpha, v)
            if ENABLE_PRUNING and beta <= alpha:
                self.nodes_pruned += 1
                break
        return v

    def min_node(self, state, depth, alpha, beta, original_agent):
        agent_label = state.current_turn
        units = state.agents[agent_label].units
        if not units:
            sim = state.clone()
            sim.end_turn()
            return self.get_search_node_value(sim, depth, alpha, beta, original_agent)

        v = float('inf')
        for act in state.get_valid_actions(agent_label, 0):
            self.nodes_explored += 1
            val = self.chance_node(state, depth, alpha, beta, original_agent, 0, act)
            v = min(v, val)
            beta = min(beta, v)
            if ENABLE_PRUNING and beta <= alpha:
                self.nodes_pruned += 1
                break
        return v

    def chance_node(self, state, depth, alpha, beta, original_agent, u_idx, action):

        agent_label = state.current_turn
        if action[0] == "Attack":
            if not ENABLE_CHANCE_EVENTS:
            # DETERMINISTIC
                sim = state.clone()
                sim.execute_unit_action(agent_label, u_idx, "Attack", action[1], roll=0.13)  # Full Success
                sim.end_turn()
                return self.get_search_node_value(sim, depth - 1, alpha, beta, original_agent)
            else:
                p_table = [(0.10, 0.1), (0.10, 0.2), (0.15, 0.35), (0.08, 0.43), (0.08, 0.51), (0.12, 0.63), (0.13, 0.76), (0.13, 0.89), (0.11, 1.0)]
                if original_agent == 'C': p_table = [(0.5, 0.35), (0.5, 0.89)]
                total_val = 0
                for prob, roll in p_table:
                    sim = state.clone()
                    sim.execute_unit_action(agent_label, u_idx, "Attack", action[1], roll=roll-0.01)
                    sim.end_turn()
                    total_val += prob * self.get_search_node_value(sim, depth - 1, alpha, beta, original_agent)
                return total_val
        else:
            sim = state.clone()
            sim.execute_unit_action(agent_label, u_idx, action[0], action[1], roll=0.5)
            sim.end_turn()
            return self.get_search_node_value(sim, depth - 1, alpha, beta, original_agent)

# --- UI Helpers ---
def setup_themes():
    with dpg.theme() as global_theme:
        with dpg.theme_component(dpg.mvAll):
            dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 12, 12)
            dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4)
    return global_theme

def render_board(game):
    if not dpg.does_item_exist("BoardCanvas"): return
    dpg.delete_item("BoardCanvas", children_only=True)
    cell_size, spacing = 55, 2
    for y in range(game.N):
        for x in range(game.M):
            owner, u_idx = game.get_unit_at(y, x)
            pmin = [x*(cell_size+spacing), y*(cell_size+spacing)]
            pmax = [pmin[0]+cell_size, pmin[1]+cell_size]
            dpg.draw_rectangle(pmin, pmax, fill=game.get_cell_color(y, x), color=(100,100,100,150), parent="BoardCanvas")
            cell = game.grid[y][x]
            if cell.owner or cell.type != '.':
                text = f"{cell.type}" if cell.type != '.' else ""
                if cell.owner: text = f"{cell.defense}"
                dpg.draw_text([pmin[0]+5, pmin[1]+5], text, size=14, parent="BoardCanvas")
            if owner and not game.agents[owner].eliminated:
                center = [pmin[0]+cell_size/2, pmin[1]+cell_size/2]
                dpg.draw_circle(center, cell_size/3, fill=(255,255,255,100), color=(255,255,255,255), parent="BoardCanvas")
                dpg.draw_text([center[0]-10, center[1]-10], f"{owner}{u_idx+1}", size=18, parent="BoardCanvas")

def update_ui(game):
    over, reason = game.is_game_over()
    dpg.set_value("UIRound", f"Round: {game.current_round} / {game.max_rounds}" if not over else f"FINISHED: {reason}")
    dpg.set_value("UITurn", f"Active: Agent {game.current_turn}" if not over else "GAME OVER")
    for l in ['A', 'B', 'C']:
        a = game.agents[l]
        dpg.set_value(f"StatScore_{l}", str(a.score))
        dpg.set_value(f"StatEnergy_{l}", str(a.energy))
        dpg.set_value(f"StatUnits_{l}", str(len(a.units)) if not a.eliminated else "0")
    dpg.set_value("LogArea", "\n".join(game.move_log[-15:]))
    render_board(game)

def step_game(game):
    over, reason = game.is_game_over()
    if over:
        return
    label = game.current_turn
    agent = game.agents[label]
    if agent.eliminated:
        game.end_turn()
        update_ui(game)
        return
    engine = SearchEngine(game)
    total_nodes, total_pruned, total_utility, last_act = 0, 0, 0, "Wait"
    # Search and execute actions for each unit
    for i in range(len(agent.units)-1, -1, -1):
        res, val = engine.search(label, i, agent.max_depth)
        total_nodes += engine.nodes_explored
        total_pruned += engine.nodes_pruned
        total_utility += val
        last_act = res[0]
        
        # Execute action and capture detailed outcome for the GUI log
        outcome = game.execute_unit_action(label, i, res[0], res[1])
        game.move_log.append(f"R{game.current_round} {label}: {outcome}")

    game.stats[label]['explored'] += total_nodes
    game.stats[label]['pruned'] += total_pruned
    
    # Original summary report for terminal and results.txt
    report = (f"Move {game.current_round} | Agent {label} | Action: {last_act}\n"
              f"Nodes explored: {total_nodes:,} | Pruned: {total_pruned:,}\n"
              f"Avg Utility: {total_utility/max(1,len(agent.units)):.2f}\n")
    print(report)
    with open("results.txt", "a") as f: f.write(report + "\n")
    
    game.end_turn()
    if game.is_game_over()[0]: display_summary(game)
    update_ui(game)

def display_summary(game):
    over, reason = game.is_game_over()
    
    # Calculate winner by score
    scores = [(l, a.score) for l, a in game.agents.items()]
    scores.sort(key=lambda x: x[1], reverse=True)
    w_label, w_score = scores[0]
    
    summary = "\n=== FINAL SUMMARY TABLE ===\n"
    summary += f"{'Agent':<10} | {'Explored':<12} | {'Pruned':<12} | {'Efficiency'}\n"
    summary += "-" * 55 + "\n"
    for l in ['A', 'B', 'C']:
        s = game.stats[l]
        eff = (s['pruned']/s['explored']*100) if s['explored'] > 0 else 0
        summary += f"{l:<10} | {s['explored']:<12,} | {s['pruned']:<12,} | {eff:.1f}%\n"
    
    if "eliminated" in reason or "rounds reached" in reason:
        res_winner = f"Agent {w_label} (Score: {w_score})"
    else:
        res_winner = reason
        
    summary += f"\nGame Over Reason: {reason}\n"
    summary += f"Final Winner: {res_winner}\n"
    
    print(summary)
    with open("results.txt", "a") as f: f.write(summary)

def load_board(filename):
    if not os.path.exists(filename): return None
    with open(filename, 'r') as f:
        lines = [l.strip() for l in f.readlines() if l.strip()]
    n_mr = lines[0].split()
    N, M, R = int(n_mr[0]), int(n_mr[1]), int(n_mr[2])
    grid = [list(lines[i+1]) for i in range(N)]
    starts = [(int(p.split()[0]), int(p.split()[1])) for p in lines[N+1:N+4]]
    return GameState(N, M, R, grid, starts)

def main():
    game = load_board("board.txt")
    if not game: return
    dpg.create_context()
    global_theme = setup_themes()
    dpg.bind_theme(global_theme)
    with dpg.window(label="Stochastic Battlefield", width=1200, height=850):
        with dpg.group(horizontal=True):
            with dpg.child_window(width=650, height=750):
                dpg.add_text("BATTLEFIELD GRID")
                with dpg.drawlist(width=600, height=600, tag="BoardCanvas"): pass
            with dpg.child_window(width=500):
                dpg.add_text("Round: 1", tag="UIRound")
                dpg.add_text("Active: Agent A", tag="UITurn")
                with dpg.table(header_row=True, borders_innerH=True, borders_outerH=True, borders_innerV=True, borders_outerV=True):
                    for h in ["Agent", "Score", "Energy", "Units"]: dpg.add_table_column(label=h)
                    for l in ['A', 'B', 'C']:
                        with dpg.table_row():
                            dpg.add_text(f"Agent {l}")
                            for field in ["Score", "Energy", "Units"]: dpg.add_text("0", tag=f"Stat{field}_{l}")
                dpg.add_input_text(multiline=True, readonly=True, tag="LogArea", height=200, width=480)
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
