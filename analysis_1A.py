# #=============================================================================================================================
# # AE4423 Airline Planning & Optimisation - Assignment Part 1, Question 1A
# # Supporting analyses: Task 1 (route list) and Task 6 (electric aircraft scenarios)
# # Group 17 - Southern Star (hub: Madrid)
# # Names / student IDs: ...
# #
# # This script does NOT contain its own model: it loads the model file (MODEL_FILE) and re-uses its functions, so any
# # change to the model is automatically used here. Run it from the same folder as the model file and DemandGroup17.xlsx.
# #
# #   Part 1 (Task 1): exports all feasible routes per aircraft type to routes_1A.xlsx and prints a summary table.
# #   Part 2 (Task 6): solves the model for a set of electric-aircraft scenarios (battery range, charging time, fuel price,
# #                    lease cost, slots, forced electric aircraft) and writes task6_scenarios.xlsx + two figures.
# #=============================================================================================================================
import importlib.util
import gurobipy
from gurobipy import GRB
from openpyxl import Workbook
from time import time

MODEL_FILE = "part1.test.py"              # model to analyse: "part1.py" (weekly block hours) or "part1.test.py" (daily patterns)
DATA_FILE  = "DemandGroup17.xlsx"
RUN_PART1  = True                    # Task 1: route list
RUN_PART2  = True                    # Task 6: scenarios (about 1-3 min of solver time per scenario)

# index of each field in the AC_DATA tuples of the model file
SPEED, SEATS, TAT, CHARGE, RANGE, RUNWAY, LEASE, CX, CT, CF, BATTERY, BT, ELECTRIC = range(13)

# Task 6 scenarios: one change at a time w.r.t. the base case, plus one combined "future" scenario.
#   range   : battery range factor for the electric aircraft (battery capacity scaled by the same factor, so energy per km
#             - and therefore energy cost per km - stays the same: better energy density, same consumption)
#   charge  : factor on the charging time of the electric aircraft
#   fuel    : factor on the kerosene price
#   e_lease : factor on the lease cost of the electric aircraft
#   slots   : factor on the weekly slots at every spoke
#   min_ac5 : minimum number of AC5 that must be leased (forces electric aircraft into the fleet)
SCENARIOS = [
    dict(name='Base case'),
    dict(name='Range x1.5',               range=1.5),
    dict(name='Range x2',                 range=2.0),
    dict(name='Range x2.5',               range=2.5),
    dict(name='Range x3',                 range=3.0),
    dict(name='No charging time',         charge=0.0),
    dict(name='Fuel price x1.5',          fuel=1.5),
    dict(name='Fuel price x2',            fuel=2.0),
    dict(name='Electric lease -50%',      e_lease=0.5),
    dict(name='Slots x2',                 slots=2.0),
    dict(name='Forced 1 x AC5',           min_ac5=1),
    dict(name='Future (2035)',            range=2.0, charge=0.5, fuel=1.5, e_lease=0.75),
]


#=============================================================================================================================
#  Load the model file as a module (works for file names with dots, e.g. part1.test.py)
#=============================================================================================================================
def load_model(path):
    spec = importlib.util.spec_from_file_location("network_model", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = load_model(MODEL_FILE)
BASE_AC_DATA = {k: tuple(v) for k, v in M.AC_DATA.items()}
BASE_FUEL    = M.FUEL


def build_inputs(sc):
    """Apply the parameter changes of scenario sc and build airports, aircraft, distances, yields and routes."""
    data = {k: list(v) for k, v in BASE_AC_DATA.items()}
    for k, v in data.items():
        if v[ELECTRIC]:
            v[RANGE]   *= sc.get('range', 1.0)
            v[BATTERY] *= sc.get('range', 1.0)          # same energy per km
            v[CHARGE]  *= sc.get('charge', 1.0)
            v[LEASE]   *= sc.get('e_lease', 1.0)
    M.FUEL = BASE_FUEL * sc.get('fuel', 1.0)            # leg_cost() reads the module-level FUEL

    hub, Airports, q = M.read_data(DATA_FILE)
    for s, A in Airports.items():
        if s != hub:
            A.slots = int(round(A.slots * sc.get('slots', 1.0)))
    Aircrafts = {k: M.Aircraft(k, tuple(v)) for k, v in data.items()}
    d = {(i, j): M.distance(Airports[i], Airports[j]) for i in Airports for j in Airports if i != j}
    Y = {(i, j): 5.9 * d[i, j]**-0.76 + 0.043 for (i, j) in d}
    Routes = M.generate_routes(hub, Airports, Aircrafts, d)
    return hub, Airports, q, Aircrafts, d, Y, Routes


#=============================================================================================================================
#  PART 1 - Task 1: list of all feasible routes per aircraft type
#=============================================================================================================================
def export_routes(fname='routes_1A.xlsx'):
    hub, Airports, q, Aircrafts, d, Y, Routes = build_inputs({})
    n_spokes = len(Airports) - 1
    print('\n================ TASK 1: ROUTE GENERATION ================')
    print(f'Candidate routes: {n_spokes} out-and-back (H-i-H) + {n_spokes * (n_spokes - 1)} triangular (H-i-j-H) '
          f'= {n_spokes + n_spokes * (n_spokes - 1)}')
    print(f'Routes feasible for at least one aircraft type: {len(Routes)}')
    print(f'{"Aircraft":<10}{"H-i-H":>8}{"H-i-j-H":>10}{"Total":>8}')
    for k in Aircrafts:
        n2 = sum(1 for r in Routes if k in r.types and len(r.spokes) == 1)
        n3 = sum(1 for r in Routes if k in r.types and len(r.spokes) == 2)
        print(f'{"AC" + str(k):<10}{n2:>8}{n3:>10}{n2 + n3:>8}')

    wb = Workbook()
    ws = wb.active
    ws.title = 'Routes'
    ws.append(['Route', 'Type', 'Distance [km]'] + [f'AC{k} feasible' for k in Aircrafts]
              + [f'AC{k} time/rotation [h]' for k in Aircrafts] + [f'AC{k} cost/rotation [EUR]' for k in Aircrafts])
    for r in Routes:
        ws.append([r.name(), 'H-i-H' if len(r.spokes) == 1 else 'H-i-j-H', round(sum(d[a, b] for a, b in r.legs), 1)]
                  + ['yes' if k in r.types else '' for k in Aircrafts]
                  + [round(r.time[k], 2) if k in r.types else None for k in Aircrafts]
                  + [round(r.cost[k], 0) if k in r.types else None for k in Aircrafts])
    wb.save(fname)
    print(f'Full route list written to {fname}')


#=============================================================================================================================
#  PART 2 - Task 6: electric aircraft scenarios
#=============================================================================================================================
CAPTURED = {}


def capture_results(*args):
    """Replaces the model file's print function during the scenario runs. The first 7 arguments are the same in both
    model versions: (model, hub, Airports, Aircrafts, Routes, z, AC, ...). Only the numbers needed here are stored."""
    model, hub, Airports, Aircrafts, Routes, z, AC = args[:7]
    CAPTURED.update(model=model, Aircrafts=Aircrafts, Routes=Routes,
                    z={key: var.X for key, var in z.items()}, AC={k: var.X for k, var in AC.items()},
                    profit=model.ObjVal, gap=model.MIPGap)


def make_model_class(min_ac5):
    """Gurobi Model subclass that adds 'AC(5) >= min_ac5' just before optimising (used for the forced-electric case)."""
    class ForcedModel(gurobipy.Model):
        def optimize(self, *a, **kw):
            if min_ac5:
                self.update()
                self.addConstr(self.getVarByName('AC(5)') >= min_ac5, name='ForceAC5')
            return super().optimize(*a, **kw)
    return ForcedModel


def run_scenario(sc):
    hub, Airports, q, Aircrafts, d, Y, Routes = build_inputs(sc)
    M.print_model_result = capture_results              # collect numbers instead of printing the full report
    M.plot_results = lambda *a, **kw: None              # keep the figures of the main run
    M.Model = make_model_class(sc.get('min_ac5', 0))
    CAPTURED.clear()
    t0 = time()
    M.Network_Fleet_Problem(hub, Airports, Aircrafts, Routes, q, d, Y)
    run_time = time() - t0

    z, AC = CAPTURED['z'], CAPTURED['AC']
    elec = [k for k in Aircrafts if Aircrafts[k].electric]
    ask = {k: 0.0 for k in Aircrafts}
    for (r, k), f in z.items():
        ask[k] += round(f) * Aircrafts[k].seats * sum(d[a, b] for a, b in Routes[r].legs)
    total_ask = sum(ask.values())
    row = dict(name=sc['name'],
               profit=CAPTURED['profit'],
               gap=CAPTURED['gap'],
               elec_routes=sum(1 for r in Routes if any(k in r.types for k in elec)),
               elec_rotations=sum(round(f) for (r, k), f in z.items() if k in elec),
               elec_ask_share=sum(ask[k] for k in elec) / total_ask if total_ask else 0,
               run_time=run_time)
    for k in Aircrafts:
        row[f'AC{k}'] = round(AC[k])
    return row


def run_scenarios(fname='task6_scenarios.xlsx'):
    gurobipy.setParam('OutputFlag', 0)                  # silent solver; progress is printed below
    print(f'\n================ TASK 6: ELECTRIC AIRCRAFT SCENARIOS ({MODEL_FILE}) ================')
    rows = []
    for n, sc in enumerate(SCENARIOS, 1):
        print(f'[{n}/{len(SCENARIOS)}] {sc["name"]} ...', end=' ', flush=True)
        row = run_scenario(sc)
        rows.append(row)
        print(f'profit {row["profit"]:,.0f} EUR | fleet ' +
              ' '.join(f'AC{k}:{row[f"AC{k}"]}' for k in BASE_AC_DATA if row[f'AC{k}']) +
              f' | electric rotations {row["elec_rotations"]} | {row["run_time"]:.0f} s')
    M.FUEL = BASE_FUEL

    base = rows[0]['profit']
    wb = Workbook()
    ws = wb.active
    ws.title = 'Scenarios'
    ws.append(['Scenario', 'Weekly profit [EUR]', 'Change vs base [EUR]', 'MIP gap [%]']
              + [f'AC{k}' for k in BASE_AC_DATA]
              + ['Routes flyable by electric AC', 'Electric rotations/week', 'Electric share of ASK [%]', 'Run time [s]'])
    for r in rows:
        ws.append([r['name'], round(r['profit']), round(r['profit'] - base), round(100 * r['gap'], 4)]
                  + [r[f'AC{k}'] for k in BASE_AC_DATA]
                  + [r['elec_routes'], r['elec_rotations'], round(100 * r['elec_ask_share'], 1), round(r['run_time'])])
    wb.save(fname)
    print(f'Scenario table written to {fname}')
    plot_scenarios(rows)


#=============================================================================================================================
#  Figures for Task 6
#=============================================================================================================================
def plot_scenarios(rows):
    import matplotlib.pyplot as plt
    INK, MUTED, GRID = '#0b0b0b', '#898781', '#e1e0d9'
    BLUE, AQUA = '#2a78d6', '#1baf7a'

    # ---- Figure A: how many routes the electric aircraft can fly vs battery range (route generation only, no solving)
    factors = [1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 2.75, 3.0]
    n4, n5 = [], []
    for f in factors:
        _, _, _, Aircrafts, _, _, Routes = build_inputs(dict(range=f))
        n4.append(sum(1 for r in Routes if 4 in r.types))
        n5.append(sum(1 for r in Routes if 5 in r.types))
    M.FUEL = BASE_FUEL

    fig, ax = plt.subplots(figsize=(6.5, 4))
    ax.plot(factors, n5, color=BLUE, lw=2, marker='o', ms=6, label='AC5 (electric regional)')
    ax.plot(factors, n4, color=AQUA, lw=2, marker='s', ms=6, label='AC4 (electric twinprop)')
    ax.set_xlabel('Battery range relative to today', fontsize=9, color=INK)
    ax.set_ylabel('Feasible routes', fontsize=9, color=INK)
    ax.set_title('Routes the electric aircraft can fly vs battery range', fontsize=11, color=INK, loc='left')
    ax.legend(frameon=False, fontsize=8, loc='upper left')
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    ax.grid(axis='y', color=GRID, lw=0.5)
    ax.tick_params(colors=MUTED)
    fig.tight_layout()
    fig.savefig('task6_electric_routes_vs_range.png', dpi=300, bbox_inches='tight')

    # ---- Figure B: weekly profit per scenario, labelled with the number of electric aircraft leased
    names = [r['name'] for r in rows][::-1]
    profit = [r['profit'] / 1000 for r in rows][::-1]
    n_elec = [sum(r[f'AC{k}'] for k in BASE_AC_DATA if BASE_AC_DATA[k][ELECTRIC]) for r in rows][::-1]
    fig, ax = plt.subplots(figsize=(7, 5))
    ax.barh(range(len(names)), profit, height=0.6, color=BLUE)
    ax.axvline(rows[0]['profit'] / 1000, color=MUTED, lw=1, ls='--')
    for i, (p, e) in enumerate(zip(profit, n_elec)):
        ax.text(p + max(profit) * 0.01, i, f'{p:,.1f}k  |  {e} electric AC', va='center', fontsize=8, color=INK)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=8)
    ax.set_xlabel('Weekly profit [thousand EUR]   (dashed line = base case)', fontsize=9, color=INK)
    ax.set_title('Weekly profit per scenario', fontsize=11, color=INK, loc='left')
    ax.set_xlim(0, max(profit) * 1.35)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    ax.grid(axis='x', color=GRID, lw=0.5)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED)
    fig.tight_layout()
    fig.savefig('task6_profit_per_scenario.png', dpi=300, bbox_inches='tight')
    plt.close('all')
    print('Figures saved: task6_electric_routes_vs_range.png, task6_profit_per_scenario.png')


#=============================================================================================================================
#  Run
#=============================================================================================================================
if __name__ == '__main__':
    if RUN_PART1:
        export_routes()
    if RUN_PART2:
        run_scenarios()