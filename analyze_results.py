import re
import os

def parse_results_file(filepath):
    with open(filepath, 'r') as f:
        content = f.read()

    # Split by games
    games = content.split("=== FINAL SUMMARY TABLE ===")
    
    parsed_games = []
    
    for i in range(len(games)-1):
        summary_part = games[i+1].split("Move 1 |")[0] if i+1 < len(games)-1 else games[i+1]
        
        # Extract winner and score
        winner_match = re.search(r"Final Winner: Agent ([ABC]) \(Score: (\d+)\)", summary_part)
        winner = winner_match.group(1) if winner_match else None
        
        # Find scores for all agents in the summary part
        stats = {}
        for line in summary_part.split('\n'):
            match = re.search(r"([ABC])\s+\|\s+([\d,]+)\s+\|\s+([\d,]+)\s+\|\s+([\d.]+)", line)
            if match:
                agent = match.group(1)
                explored = int(match.group(2).replace(',', ''))
                pruned = int(match.group(3).replace(',', ''))
                efficiency = float(match.group(4))
                stats[agent] = {
                    'explored': explored,
                    'pruned': pruned,
                    'efficiency': efficiency
                }
        
        # Count moves per agent in this game
        game_loop_part = games[i]
        moves = {'A': 0, 'B': 0, 'C': 0}
        move_matches = re.findall(r"Move \d+ \| Agent ([ABC])", game_loop_part)
        for m in move_matches:
            moves[m] += 1
            
        for agent in stats:
            if moves[agent] > 0:
                stats[agent]['avg_explored_per_turn'] = stats[agent]['explored'] / moves[agent]
            else:
                stats[agent]['avg_explored_per_turn'] = 0
                
        parsed_games.append({
            'winner': winner,
            'winner_score': int(winner_match.group(2)) if winner_match else 0,
            'stats': stats
        })
        
    return parsed_games

def analyze():
    files = {
        'depth_5': 'results_DEPTH_A_5.txt',
        'depth_7': 'results_DEPTH_A_7.txt',
        'deterministic': 'results_Deterministic.txt',
        'deterministic_noprune': 'results_Deterministic_NoPrune.txt'
    }
    
    analysis = {}
    
    for key, filename in files.items():
        if os.path.exists(filename):
            data = parse_results_file(filename)
            analysis[key] = data
            
    print("# Statistical Analysis Results\n")
    
    for key, data in analysis.items():
        if not data: continue
        print(f"## Dataset: {key}")
        num_games = len(data)
        wins = {'A': 0, 'B': 0, 'C': 0}
        total_explored = {'A': 0, 'B': 0, 'C': 0}
        total_efficiency = {'A': 0, 'B': 0, 'C': 0}
        total_avg_explored = {'A': 0, 'B': 0, 'C': 0}
        
        for game in data:
            if game['winner']:
                wins[game['winner']] += 1
            for agent, stats in game['stats'].items():
                total_explored[agent] += stats['explored']
                total_efficiency[agent] += stats['efficiency']
                total_avg_explored[agent] += stats['avg_explored_per_turn']
                
        print(f"Games analyzed: {num_games}")
        print("### Win Rates:")
        for agent in ['A', 'B', 'C']:
            print(f"- Agent {agent}: {wins[agent]/num_games:.2%}")
            
        print("\n### Average Stats per Game:")
        for agent in ['A', 'B', 'C']:
            print(f"- Agent {agent}:")
            print(f"  - Avg Total Nodes Explored: {total_explored[agent]/num_games:,.1f}")
            print(f"  - Avg Pruning Efficiency: {total_efficiency[agent]/num_games:.2f}%")
            print(f"  - Avg Nodes per Turn: {total_avg_explored[agent]/num_games:,.1f}")
        print("\n" + "="*30 + "\n")

    # Comparison A: Depth 5 vs Depth 7 for Agent A
    if 'depth_5' in analysis and 'depth_7' in analysis:
        d5_a = analysis['depth_5']
        d7_a = analysis['depth_7']
        
        avg_d5_explored = sum(g['stats']['A']['explored'] for g in d5_a) / len(d5_a)
        avg_d7_explored = sum(g['stats']['A']['explored'] for g in d7_a) / len(d7_a)
        
        d5_wins = sum(1 for g in d5_a if g['winner'] == 'A') / len(d5_a)
        d7_wins = sum(1 for g in d7_a if g['winner'] == 'A') / len(d7_a)
        
        print("## Impact of Depth Limit (Agent A)")
        print(f"- Depth 5 Avg Explored: {avg_d5_explored:,.1f}")
        print(f"- Depth 7 Avg Explored: {avg_d7_explored:,.1f}")
        print(f"- Depth 5 Win Rate: {d5_wins:.2%}")
        print(f"- Depth 7 Win Rate: {d7_wins:.2%}")
        print(f"- Search Effort Increase: {avg_d7_explored/avg_d5_explored:.2f}x")
        print("\n")

    # Comparison B: Deterministic vs Stochastic 
    # using Depth 5 as baseline if it corresponds
    if 'deterministic' in analysis and 'depth_5' in analysis:
        det = analysis['deterministic']
        stoch = analysis['depth_5'] 
        
        det_wins = {'A': 0, 'B': 0, 'C': 0}
        for g in det: 
            if g['winner']: det_wins[g['winner']] += 1
            
        stoch_wins = {'A': 0, 'B': 0, 'C': 0}
        for g in stoch:
            if g['winner']: stoch_wins[g['winner']] += 1
            
        print("## Impact of Stochasticity")
        print("| Agent | Deterministic Win Rate | Stochastic (D5) Win Rate |")
        print("|-------|------------------------|---------------------------|")
        for agent in ['A', 'B', 'C']:
            print(f"| {agent} | {det_wins[agent]/len(det):.2%} | {stoch_wins[agent]/len(stoch):.2%} |")

    # Comparison C: Pruning Impact
    if 'deterministic' in analysis and 'deterministic_noprune' in analysis:
        det = analysis['deterministic']
        noprune = analysis['deterministic_noprune']
        
        print("\n## Impact of Alpha-Beta Pruning (Deterministic Mode)")
        print("| Agent | With Pruning (Avg Nodes) | Without Pruning (Avg Nodes) | Efficiency Gain |")
        print("|-------|-------------------------|----------------------------|-----------------|")
        for agent in ['A', 'B', 'C']:
            avg_with = sum(g['stats'][agent]['explored'] for g in det) / len(det)
            avg_without = sum(g['stats'][agent]['explored'] for g in noprune) / len(noprune)
            gain = (avg_without / avg_with) if avg_with > 0 else 0
            print(f"| {agent} | {avg_with:,.1f} | {avg_without:,.1f} | {gain:.2f}x fewer nodes |")

if __name__ == "__main__":
    analyze()
