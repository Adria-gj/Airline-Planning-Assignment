# #=============================================================================================================================
# # AE4423 Airline Planning & Optimisation - Assignment Part 1, Question 1A, Task 6
# # Tipping-point analysis: how much better would the electric aircraft (AC5) have to be to enter the optimal fleet?
# # Group 17 - Southern Star (hub: Madrid)
# # Names / student IDs: ...
# #
# # Method
# #   1. Open the network: AC5 battery range x RANGE_FACTOR (battery capacity scaled by the same factor, so the energy per
# #      km stays the same). With today's range AC5 can only fly Madrid-Barcelona, so no other improvement could matter.
# #   2. For ONE parameter at a time, move it from today's value towards its most optimistic REALISTIC value. 'level' t in [0, 1] means
# #      value = today + t * (extreme - today). Bisection on t finds the smallest improvement at which the optimiser leases
# #      at least one AC5 (assumes that a better AC5 is never less attractive, i.e. monotonic behaviour).
# #   3. Everything else is kept at the base-case values. Finally all realistic maxima are combined in one run.
# #
# # Like analysis_1A.py, this script has no model of its own: it loads MODEL_FILE and re-uses its functions.
# #=============================================================================================================================
import importlib.util
import gurobipy
from openpyxl import Workbook
from time import time

MODEL_FILE   = "part1.test.py"            # "part1.py" (weekly block hours) or "part1.test.py" (daily patterns)
DATA_FILE    = "DemandGroup17.xlsx"
RANGE_FACTOR = 2.0                   # AC5 range multiplier: x2 ~ battery energy density expected around 2035 (realistic);
                                     # set to 3.0 for an optimistic long-term case (31 feasible AC5 routes instead of 4)
BISECTION_STEPS = 4                  # 4 steps -> improvement found to within 1/16 = 6% of the search interval

# field indices of the AC_DATA tuples in the model file
SPEED, SEATS, TAT, CHARGE, RANGE, RUNWAY, LEASE, CX, CT, CF, BATTERY, BT, ELECTRIC = range(13)
K_ELEC = 5                           # aircraft type that is improved (AC5, electric regional)

# parameter, AC_DATA field, most optimistic REALISTIC value, unit, justification (for the report)
PARAMETERS = [
    ('Lease cost',          LEASE, 8000, 'EUR/week', '-50%: series production, simpler electric drivetrain'),
    ('Seats',               SEATS, 60,   'seats',    '+25%: lighter batteries traded for payload'),
    ('Cruise speed',        SPEED, 550,  'km/h',     '+15%: upper limit for propeller aircraft (turboprop speed)'),
    ('Block time',          BT,    12,   'h/day',    '+3 h: same daily availability as the kerosene regional aircraft'),
    ('Time-based cost CT',  CT,    560,  'EUR/h',    '-25%: lower maintenance of electric motors (crew cost remains)'),
]
COMBINED = True                      # also test all realistic maxima at the same time (one extra solve)

#=============================================================================================================================
#  Model loading and inputs
#=============================================================================================================================
def load_model(path):
    spec = importlib.util.spec_from_file_location("network_model", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = load_model(MODEL_FILE)
BASE_AC_DATA = {k: tuple(v) for k, v in M.AC_DATA.items()}


def build_inputs(changes):
    """changes = {field: new value} for AC5. Range is always multiplied by RANGE_FACTOR (with the battery capacity)."""
    data = {k: list(v) for k, v in BASE_AC_DATA.items()}
    data[K_ELEC][RANGE]   *= RANGE_FACTOR
    data[K_ELEC][BATTERY] *= RANGE_FACTOR                 # same energy per km
    for field, value in changes.items():
        data[K_ELEC][field] = value
    hub, Airports, q = M.read_data(DATA_FILE)
    Aircrafts = {k: M.Aircraft(k, tuple(v)) for k, v in data.items()}
    d = {(i, j): M.distance(Airports[i], Airports[j]) for i in Airports for j in Airports if i != j}
    Y = {(i, j): 5.9 * d[i, j]**-0.76 + 0.043 for (i, j) in d}
    Routes = M.generate_routes(hub, Airports, Aircrafts, d)
    return hub, Airports, q, Aircrafts, d, Y, Routes


#=============================================================================================================================
#  One solve: does AC5 enter the optimal fleet?
#=============================================================================================================================
CAPTURED = {}


def capture_results(*args):
    """Replaces the model's print function; the first 7 arguments are (model, hub, Airports, Aircrafts, Routes, z, AC)."""
    model, hub, Airports, Aircrafts, Routes, z, AC = args[:7]
    CAPTURED.update(profit=model.ObjVal, gap=model.MIPGap,
                    AC={k: round(v.X) for k, v in AC.items()},
                    elec_routes={Routes[r].name(): round(v.X) for (r, k), v in z.items() if k == K_ELEC and v.X > 0.5})


def solve(changes):
    hub, Airports, q, Aircrafts, d, Y, Routes = build_inputs(changes)
    M.print_model_result = capture_results
    M.plot_results = lambda *a, **kw: None
    CAPTURED.clear()
    t0 = time()
    M.Network_Fleet_Problem(hub, Airports, Aircrafts, Routes, q, d, Y)
    res = dict(CAPTURED, run_time=time() - t0)
    res['entered'] = res['AC'][K_ELEC] >= 1
    return res


def value_at(field, extreme, t):
    base = BASE_AC_DATA[K_ELEC][field]
    value = base + t * (extreme - base)
    return round(value) if field == SEATS else value            # whole seats only


def describe(res):
    fleet = ' '.join(f'AC{k}:{n}' for k, n in res['AC'].items() if n)
    return f'profit {res["profit"]:,.0f} EUR | fleet {fleet} | AC5 rotations {sum(res["elec_routes"].values())}'


#=============================================================================================================================
#  Tipping point per parameter (bisection on the improvement level t)
#=============================================================================================================================
def tipping_point(name, field, extreme, unit):
    base = BASE_AC_DATA[K_ELEC][field]
    print(f'\n--- {name}: today {base:g} {unit}, searching towards {extreme:g} {unit}')

    res_hi = solve({field: extreme})                          # first check the extreme value
    print(f'  t=1.000  {name} = {extreme:g} {unit}: {describe(res_hi)}')
    if not res_hi['entered']:
        return dict(name=name, unit=unit, base=base, extreme=extreme, reached=False, value=None, t=None, res=res_hi)

    lo, hi, best = 0.0, 1.0, res_hi                            # t=0 is the base case (range x3): AC5 not chosen
    for _ in range(BISECTION_STEPS):
        mid = (lo + hi) / 2
        res = solve({field: value_at(field, extreme, mid)})
        print(f'  t={mid:.3f}  {name} = {value_at(field, extreme, mid):g} {unit}: {describe(res)}')
        if res['entered']:
            hi, best = mid, res
        else:
            lo = mid
    return dict(name=name, unit=unit, base=base, extreme=extreme, reached=True,
                value=value_at(field, extreme, hi), t=hi, res=best)


def run():
    gurobipy.setParam('OutputFlag', 0)
    print(f'================ TASK 6: TIPPING POINT OF AC5 ({MODEL_FILE}, AC5 range x{RANGE_FACTOR:g}) ================')
    ref = solve({})
    print(f'Reference (AC5 range x{RANGE_FACTOR:g}, all else today): {describe(ref)}')

    results = [tipping_point(name, field, extreme, unit) for name, field, extreme, unit, _ in PARAMETERS]

    combined = None
    if COMBINED:
        combined = solve({field: extreme for _, field, extreme, _, _ in PARAMETERS})
        print(f'\n--- All realistic maxima at once: {describe(combined)}')

    print('\n================ SUMMARY ================')
    for r in results:
        if r['reached']:
            change = (r['value'] - r['base']) / r['base'] * 100 if r['base'] else 0
            print(f'  {r["name"]:<20}: {r["base"]:g} -> {r["value"]:g} {r["unit"]} ({change:+.0f}%)   '
                  f'AC5 then flies: {", ".join(f"{n} x{f}" for n, f in r["res"]["elec_routes"].items())}')
        else:
            print(f'  {r["name"]:<20}: AC5 not chosen even at {r["extreme"]:g} {r["unit"]}')
    if combined:
        print(f'  {"All combined":<20}: ' + ('AC5 CHOSEN, ' + ', '.join(f'{n} x{f}' for n, f in combined['elec_routes'].items())
                                             if combined['entered'] else 'AC5 not chosen'))

    wb = Workbook()
    ws = wb.active
    ws.title = 'Tipping points'
    ws.append([f'AC5 range x{RANGE_FACTOR:g}; one parameter changed at a time; bisection steps: {BISECTION_STEPS}'])
    ws.append(['Parameter', 'Unit', 'Today', 'Tested up to', 'AC5 enters at', 'Change vs today [%]',
               'Weekly profit there [EUR]', 'AC5 leased', 'AC5 routes (rotations/week)'])
    for r in results:
        res = r['res']
        ws.append([r['name'], r['unit'], r['base'], r['extreme'],
                   round(r['value'], 1) if r['reached'] else 'not reached',
                   round((r['value'] - r['base']) / r['base'] * 100) if r['reached'] and r['base'] else None,
                   round(res['profit']), res['AC'][K_ELEC],
                   ', '.join(f'{n} x{f}' for n, f in res['elec_routes'].items())])
    if combined:
        ws.append(['All realistic maxima combined', '', '', '', 'AC5 chosen' if combined['entered'] else 'not chosen',
                   None, round(combined['profit']), combined['AC'][K_ELEC],
                   ', '.join(f'{n} x{f}' for n, f in combined['elec_routes'].items())])
    wb.save('task6_tipping_points.xlsx')
    print('Table written to task6_tipping_points.xlsx')
    plot(results)


#=============================================================================================================================
#  Figure: required improvement per parameter
#=============================================================================================================================
def plot(results):
    import matplotlib.pyplot as plt
    INK, MUTED, GRID, BLUE = '#0b0b0b', '#898781', '#e1e0d9', '#2a78d6'
    names = [r['name'] for r in results][::-1]
    pct = [abs(r['value'] - r['base']) / r['base'] * 100 if r['reached'] else 0 for r in results][::-1]
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.barh(range(len(names)), pct, height=0.55, color=BLUE)
    xmax = max(pct + [100]) * 1.45
    for i, r in enumerate(results[::-1]):
        if r['reached']:
            txt = f'{r["base"]:g} -> {r["value"]:g} {r["unit"]}'
        else:
            txt = f'not chosen even at {r["extreme"]:g} {r["unit"]} (realistic max)'
        ax.text(pct[i] + xmax * 0.01, i, txt, va='center', fontsize=8, color=INK if r['reached'] else MUTED)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=8)
    ax.set_xlim(0, xmax)
    ax.set_xlabel('Improvement needed for AC5 to enter the fleet [% vs today]', fontsize=9, color=INK)
    ax.set_title(f'AC5 tipping points within realistic limits (range x{RANGE_FACTOR:g})', fontsize=11,
                 color=INK, loc='left')
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    ax.grid(axis='x', color=GRID, lw=0.5)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED)
    fig.tight_layout()
    fig.savefig('task6_tipping_points.png', dpi=300, bbox_inches='tight')
    plt.close('all')
    print('Figure saved: task6_tipping_points.png')


if __name__ == '__main__':
    run()