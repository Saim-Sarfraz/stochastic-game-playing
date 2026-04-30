import dearpygui.dearpygui as dpg
import os
import random
import math

COMBAT_PROBABILITIES = {
    (1, 2): {"prob": 0.10, "outcome": "Fail", "energy_loss": 1},
    (3,): {"prob": 0.15, "outcome": "Fail", "energy_loss": 0},
    (4, 5): {"prob": 0.08, "outcome": "Partial", "neutralize_only": True},
    (6,): {"prob": 0.12, "outcome": "Partial", "advance": True},
    (7, 8): {"prob": 0.13, "outcome": "Full Success", "damage": 1},
    (9,): {"prob": 0.11, "outcome": "Critical Hit", "damage": 1, "bonus_score": 2}
}

MINEFIELD_PROBABILITIES = {
    "Safe": 0.40,
    "Energy Drain": 0.30,
    "Unit Disabled": 0.20,
    "Mine Detonation": 0.10
}

class Unit:
    def __init__(self, agent_id, pos):
        self.agent_id = agent_id
        self.pos = pos # (x, y)
        self.disabled_turns = 0

class Agent:
    def __init__(self, id, label, depth, range_val, start_pos):
        self.id = id
        self.label = label
        self.max_depth = depth
        self.observable_range = range_val
        self.energy = 20
        self.score = 0
        self.units = [Unit(id, start_pos), Unit(id, start_pos)]
        self.eliminated = False

class Cell:
    def __init__(self, type='.', owner=None, defense=1):
        self.type = type # '.', 'X', 'F', 'M'
        self.owner = owner # 'A', 'B', 'C' or None
        self.defense = defense

class GameState:
    def __init__(self, N, M, R, board_grid, agent_starts):
        self.N = N
        self.M = M
        self.max_rounds = R
        self.current_round = 1
        self.current_turn = 'A'
        self.move_log = []
        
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
        if cell.type == 'X': return (50, 50, 50, 255)
        if cell.type == 'F': 
            if cell.owner == 'A': return (255, 120, 120, 255)
            if cell.owner == 'B': return (120, 120, 255, 255)
            if cell.owner == 'C': return (120, 255, 120, 255)
            return (255, 215, 0, 255)
        if cell.type == 'M': return (139, 69, 19, 255)
        if cell.owner == 'A': return (200, 0, 0, 255)
        if cell.owner == 'B': return (0, 0, 200, 255)
        if cell.owner == 'C': return (0, 200, 0, 255)
        return (200, 200, 200, 255)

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
        
        if agent.energy <= 0: return f"{agent_label} has no energy."
        agent.energy -= 1
        
        if action_type == "Wait": return f"Unit {unit_idx+1} waited."
        
        nx, ny = target_pos
        target = self.grid[ny][nx]
        
        if action_type == "Move":
            if not target.owner:
                target.owner = agent_label
                unit.pos = (nx, ny)
                self.trigger_minefield(agent, unit, nx, ny)
                return f"Unit {unit_idx+1} captured ({nx},{ny})."
            elif target.owner != agent_label:
                outcome, effects = self.resolve_combat()
                if outcome == "Fail":
                    agent.energy -= effects.get("energy", 0)
                    return f"Attack failed at ({nx},{ny})."
                elif outcome == "Partial":
                    target.owner = None
                    target.defense = 2 if target.type == 'F' else 1
                    if effects.get("advance"):
                        unit.pos = (nx, ny)
                        self.trigger_minefield(agent, unit, nx, ny)
                        return f"Partial success! Captured and advanced."
                    return f"Partial success! Cell neutralized."
                else: 
                    target.defense -= 1
                    msg = f"{outcome}! Defense: {target.defense}."
                    if target.defense <= 0:
                        target.owner = agent_label
                        target.defense = 2 if target.type == 'F' else 1
                        unit.pos = (nx, ny)
                        self.trigger_minefield(agent, unit, nx, ny)
                        msg += " Captured!"
                    if "bonus" in effects: agent.score += effects["bonus"]
                    return msg
            else: # Moving to own cell
                unit.pos = (nx, ny)
                return f"Unit {unit_idx+1} moved to ({nx},{ny})."

        if action_type == "Attack":
            outcome, effects = self.resolve_combat()
            if outcome == "Fail":
                agent.energy -= effects.get("energy", 0)
                return f"Ranged attack failed."
            elif outcome == "Partial":
                target.owner = None
                target.defense = 2 if target.type == 'F' else 1
                return f"Partial success! Cell neutralized."
            else:
                target.defense -= 1
                msg = f"{outcome}! Defense: {target.defense}."
                if target.defense <= 0:
                    target.owner = agent_label
                    target.defense = 2 if target.type == 'F' else 1
                    msg += " Captured from distance!"
                if "bonus" in effects: agent.score += effects["bonus"]
                return msg

        if action_type == "Fortify":
            target.defense += 1
            return f"Fortified to {target.defense}."
            
        return "Action completed."

    def trigger_minefield(self, agent, unit, x, y):
        if self.grid[y][x].type == 'M':
            roll = random.random()
            if roll <= 0.40: return # Safe
            elif roll <= 0.70: agent.energy -= 3 # Energy drain
            elif roll <= 0.90: unit.disabled_turns = 2 # Disabled
            else: 
                self.grid[y][x].type = 'X' # Detonation
                self.grid[y][x].defense = 999
                agent.energy -= 5

    def end_turn(self):
        next_map = {'A': 'B', 'B': 'C', 'C': 'A'}
        self.current_turn = next_map[self.current_turn]
        
        # Check if units are disabled and decrement
        for agent in self.agents.values():
            for unit in agent.units:
                if unit.disabled_turns > 0:
                    unit.disabled_turns -= 1
        
        if self.current_turn == 'A':
            self.current_round += 1
            self.apply_round_scoring()
            self.trigger_environmental_event()

    def apply_round_scoring(self):
        for y in range(self.N):
            for x in range(self.M):
                cell = self.grid[y][x]
                if cell.owner:
                    val = 3 if cell.type == 'F' else 1
                    self.agents[cell.owner].score += val

    def trigger_environmental_event(self):
        event_roll = random.choice(["Supply Drop", "Earthquake", "Reinforcement", "Fog of War"])
        msg = f"Event: {event_roll}"
        
        if event_roll == "Supply Drop":
            empty_cells = [(x, y) for y in range(self.N) for x in range(self.M) if not self.grid[y][x].owner and self.grid[y][x].type == '.']
            if empty_cells:
                ex, ey = random.choice(empty_cells)
                self.grid[ey][ex].type = 'F'
                self.grid[ey][ex].defense = 2
                # Note: Instructions say "for 3 rounds", need to track this
        
        elif event_roll == "Earthquake":
            owned_cells = [(x, y) for y in range(self.N) for x in range(self.M) if self.grid[y][x].owner]
            if owned_cells:
                ox, oy = random.choice(owned_cells)
                self.grid[oy][ox].defense -= 1
                if self.grid[oy][ox].defense <= 0:
                    self.grid[oy][ox].owner = None
                    self.grid[oy][ox].type = '.' # Revert to empty
                    self.grid[oy][ox].defense = 1

        elif event_roll == "Reinforcement":
            # Agent with lowest score
            sorted_agents = sorted(self.agents.values(), key=lambda a: a.score)
            target_agent = sorted_agents[0]
            # Extra unit logic (complex, skipping full implementation for placeholder)
            pass
            
        elif event_roll == "Fog of War":
            # Temporary range halving logic to be handled in Search
            pass
            
        self.move_log.append(f"ROUND {self.current_round}: {msg}")

def load_board(filename):
    if not os.path.exists(filename): return None
    try:
        with open(filename, 'r') as f:
            lines = [l.strip() for l in f.readlines() if l.strip()]
        n_m_r = lines[0].split()
        N, M, R = int(n_m_r[0]), int(n_m_r[1]), int(n_m_r[2])
        grid = [list(lines[i+1]) for i in range(N)]
        starts = []
        for i in range(N + 1, N + 4):
            x_y = lines[i].split()
            starts.append((int(x_y[0]), int(x_y[1])))
        return GameState(N, M, R, grid, starts)
    except: return None

def render_board(game):
    if not dpg.is_item_attached("board_grid"): return
    dpg.delete_item("board_grid", children_only=True)
    for y in range(game.N):
        with dpg.group(parent="board_grid", horizontal=True):
            for x in range(game.M):
                owner, u_idx = game.get_unit_at(y, x)
                label = f"{owner}{u_idx+1}" if owner else ""
                color = game.get_cell_color(y, x)
                tag = f"cell_{y}_{x}"
                dpg.add_button(label=label, width=40, height=40, tag=tag)
                with dpg.theme() as theme:
                    with dpg.theme_component(dpg.mvButton):
                        dpg.add_theme_color(dpg.mvThemeCol_Button, color)
                dpg.bind_item_theme(tag, theme)

def step_game(game):
    label = game.current_turn
    agent = game.agents[label]
    msgs = []
    for i in range(len(agent.units)):
        actions = game.get_valid_actions(label, i)
        act = random.choice(actions)
        msgs.append(game.execute_unit_action(label, i, act[0], act[1]))
    game.end_turn()
    game.move_log.extend(msgs)
    
    # Update UI
    dpg.set_value("round_text", f"Round: {game.current_round} / {game.max_rounds}")
    dpg.set_value("turn_text", f"Turn: Agent {game.current_turn}")
    for l, a in game.agents.items():
        dpg.set_value(f"agent_{l}_stats", f"  Score: {a.score} | Energy: {a.energy}")
    render_board(game)

def main():
    game = load_board("board.txt")
    if not game: return
    dpg.create_context()
    with dpg.window(label="Stochastic Battlefield", width=1100, height=800):
        with dpg.group(horizontal=True):
            with dpg.child_window(width=600, height=600, tag="board_grid"): pass
            with dpg.child_window(width=450):
                dpg.add_text("Game Status", color=(255, 255, 0))
                dpg.add_text(f"Round: {game.current_round} / {game.max_rounds}", tag="round_text")
                dpg.add_text(f"Turn: Agent {game.current_turn}", tag="turn_text")
                dpg.add_separator()
                for label, agent in game.agents.items():
                    dpg.add_text(f"Agent {label} ({'Expert' if label=='A' else 'Intermediate' if label=='B' else 'Novice'}):")
                    dpg.add_text(f"  Score: {agent.score} | Energy: {agent.energy}", tag=f"agent_{label}_stats")
                    dpg.add_separator()
                dpg.add_button(label="Next Move", width=100, callback=lambda: step_game(game))
                dpg.add_button(label="Exit", callback=lambda: dpg.stop_dearpygui(), width=100)
    render_board(game)
    dpg.create_viewport(title='Stochastic Battlefield', width=1200, height=900)
    dpg.setup_dearpygui()
    dpg.show_viewport()
    dpg.start_dearpygui()
    dpg.destroy_context()

if __name__ == "__main__":
    main()
