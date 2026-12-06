
import importlib.util
import gurobipy
from openpyxl import Workbook
from time import time

MODEL_FILE = "part1.test.py"         # model used in the report (daily patterns)
DATA_FILE  = "DemandGroup17.xlsx"


spec = importlib.util.spec_from_file_location("model", MODEL_FILE)
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)
BASE_FUEL = M.FUEL



#  Scenarios

# Every scenario changes some inputs with respect to the base case:
#   'range'  : factor on the range of the electric aircraft. The battery capacity is scaled by the same factor, so the
#              energy per km (and the energy cost per km) stays the same: better energy density, same consumption.
#   'charge' : factor on the charging time of the electric aircraft
#   'lease'  : factor on the lease cost of the electric aircraft
#   'fuel'   : factor on the kerosene price
#   'slots'  : factor on the weekly slots of every spoke
#   'ac5'    : new absolute values for AC5 (attribute -> value), used for the realistic technology limits
#   'min_ac5': minimum number of AC5 in the fleet (forces electric aircraft in)
# Part A: scenario analysis (report table "Electric aircraft scenarios")
# Part B: realistic limits for AC5, one at a time and combined, all with range x2 (report table "AC5 improvements")
REALISTIC = {'lease': 8000, 'seats': 60, 'speed': 550, 'BT': 12, 'CT': 560}

SCENARIOS = [
    # ---- Part A ----
    dict(name='Base case'),
    dict(name='Range x1.5',            range=1.5),
    dict(name='Range x2',              range=2.0),
    dict(name='Range x2.5',            range=2.5),
    dict(name='Range x3',              range=3.0),
    dict(name='No charging time',      charge=0.0),
    dict(name='Fuel price x1.5',       fuel=1.5),
    dict(name='Fuel price x2',         fuel=2.0),
    dict(name='Electric lease -50%',   lease=0.5),
    dict(name='Slots x2',              slots=2.0),
    dict(name='Forced 1 x AC5',        min_ac5=1),
    dict(name='Future 2035',           range=2.0, charge=0.5, fuel=1.5, lease=0.75),
    # ---- Part B: range x2 + one realistic AC5 improvement at a time, then all of them together ----
    dict(name='AC5 lease 8000',        range=2.0, ac5={'lease': REALISTIC['lease']}),
    dict(name='AC5 60 seats',          range=2.0, ac5={'seats': REALISTIC['seats']}),
    dict(name='AC5 550 km/h',          range=2.0, ac5={'speed': REALISTIC['speed']}),
    dict(name='AC5 block time 12 h',   range=2.0, ac5={'BT': REALISTIC['BT']}),
    dict(name='AC5 CT 560 EUR/h',      range=2.0, ac5={'CT': REALISTIC['CT']}),
    dict(name='AC5 all realistic',     range=2.0, ac5=REALISTIC),
]


def build_scenario(sc):
    """Read the data again and apply the changes of scenario sc (same steps as the main block of the model file)."""
    hub, Airports, q = M.read_data(DATA_FILE)
    for s, A in Airports.items():
        if s != hub:
            A.slots = int(round(A.slots * sc.get('slots', 1.0)))

    Aircrafts = {k: M.Aircraft(k, M.AC_DATA[k]) for k in M.AC_DATA}
    for k, ac in Aircrafts.items():
        if ac.electric:
            ac.range   = ac.range   * sc.get('range', 1.0)
            ac.battery = ac.battery * sc.get('range', 1.0)       # same energy per km
            ac.charge  = ac.charge  * sc.get('charge', 1.0)
            ac.lease   = ac.lease   * sc.get('lease', 1.0)
    for attribute, value in sc.get('ac5', {}).items():
        setattr(Aircrafts[5], attribute, value)

    M.FUEL = BASE_FUEL * sc.get('fuel', 1.0)                     # leg_cost() of the model file uses M.FUEL
    d = {(i, j): M.distance(Airports[i], Airports[j]) for i in Airports for j in Airports if i != j}
    Y = {(i, j): 5.9 * d[i, j]**-0.76 + 0.043 for (i, j) in d}
    Routes = M.generate_routes(hub, Airports, Aircrafts, d)
    M.FUEL = BASE_FUEL
    return hub, Airports, q, Aircrafts, d, Y, Routes


RESULT = {}

def store_result(model, hub, Airports, Aircrafts, Routes, z, AC, *other):
    """Used instead of the model file's print_model_result during the scenarios: only stores what Task 6 needs."""
    RESULT['profit'] = model.ObjVal + 0.0                   # + 0.0 avoids printing '-0'
    RESULT['fleet']  = {k: round(AC[k].X) for k in Aircrafts}
    RESULT['elec']   = {Routes[r].name(): round(var.X) for (r, k), var in z.items()
                        if Aircrafts[k].electric and var.X > 0.5}


def force_ac5(n):
    """Gurobi Model that adds the constraint AC(5) >= n just before solving (only for the 'Forced 1 x AC5' scenario)."""
    class ForcedModel(gurobipy.Model):
        def optimize(self):
            self.update()
            self.addConstr(self.getVarByName('AC(5)') >= n, name='ForceAC5')
            super().optimize()
    return ForcedModel


def solve_scenario(sc):
    hub, Airports, q, Aircrafts, d, Y, Routes = build_scenario(sc)
    M.print_model_result = store_result                         # store results instead of printing the full report
    M.plot_results = lambda *args: None                         # do not overwrite the figures of the main run
    M.Model = force_ac5(sc['min_ac5']) if sc.get('min_ac5') else gurobipy.Model
    RESULT.clear()
    M.Network_Fleet_Problem(hub, Airports, Aircrafts, Routes, q, d, Y)
    RESULT['elec_routes'] = sum(1 for r in Routes if any(Aircrafts[k].electric for k in r.types))
    return dict(RESULT)


def run_scenarios():
    gurobipy.setParam('OutputFlag', 0)                          # silent solver; one line per scenario is printed
    wb = Workbook()
    ws = wb.active
    ws.append(['Scenario', 'Weekly profit [EUR]'] + [f'AC{k}' for k in M.AC_DATA]
              + ['Routes flyable by electric AC', 'Electric rotations/week', 'Electric routes'])
    for n, sc in enumerate(SCENARIOS, 1):
        start_time = time()
        res = solve_scenario(sc)
        elec_rot = sum(res['elec'].values())
        elec_txt = ', '.join(f'{name} x{f}' for name, f in res['elec'].items())
        print(f'[{n:2d}/{len(SCENARIOS)}] {sc["name"]:<22} profit {res["profit"]:>9,.0f} EUR | fleet '
              + ' '.join(f'AC{k}:{f}' for k, f in res['fleet'].items() if f)
              + f' | electric rotations {elec_rot} {elec_txt} | {time() - start_time:.0f} s')
        ws.append([sc['name'], round(res['profit'])] + [res['fleet'][k] for k in M.AC_DATA]
                  + [res['elec_routes'], elec_rot, elec_txt])
    wb.save('task6_scenarios.xlsx')
    print('Table saved: task6_scenarios.xlsx')



def plot_range_figure():
    import matplotlib.pyplot as plt
    factors = [1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 2.75, 3.0]
    n4, n5 = [], []
    for f in factors:
        hub, Airports, q, Aircrafts, d, Y, Routes = build_scenario(dict(range=f))
        n4.append(sum(1 for r in Routes if 4 in r.types))
        n5.append(sum(1 for r in Routes if 5 in r.types))

    fig, ax = plt.subplots(figsize=(6.5, 4))
    ax.plot(factors, n5, color='#2a78d6', lw=2, marker='o', ms=6, label='AC5 (electric regional)')
    ax.plot(factors, n4, color='#1baf7a', lw=2, marker='s', ms=6, label='AC4 (electric twinprop)')
    ax.set_xlabel('Battery range relative to today', fontsize=9)
    ax.set_ylabel('Feasible routes', fontsize=9)
    ax.set_title('Routes the electric aircraft can fly vs battery range', fontsize=11, loc='left')
    ax.legend(frameon=False, fontsize=8, loc='upper left')
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    ax.grid(axis='y', color='#e1e0d9', lw=0.5)
    fig.tight_layout()
    fig.savefig('task6_electric_routes_vs_range.png', dpi=300, bbox_inches='tight')
    plt.close('all')
    print('Figure saved: task6_electric_routes_vs_range.png')



#  Run the program

if __name__ == '__main__':
    plot_range_figure()
    run_scenarios()