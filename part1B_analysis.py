#=============================================================================================================================
# AE4423 Airline Planning & Optimisation - Assignment Part 1, Question 1B
# Verification and sensitivity analysis of the Passenger Mix Flow model of part1B.py
# Group 17 - Southern Star (hub: Madrid)
# Adrià Gascón Juan (5987725), Gonzalo Fernández Salamanca (5730651), Job Ruijters (5073138)
#=============================================================================================================================
#
# This script does not contain a new solution method. It re-uses the functions of part1B.py to check the results:
#   Part A: verification with the worked example of Lecture 4 (slides 36-41), for which the answer is known
#   Part B: column generation versus the FULL model (all recapture columns in the model from the start)
#   Part C: check of the dual variables: what really happens if a flight gets one seat more or less?
#   Part D: is the optimal passenger mix unique? (same integer RMP with the columns in a different order)
#   Part E: sensitivity analysis on the recapture rules, the capacity and the demand
#   Part F: effect of the number of columns that is added per iteration (+ convergence figure for the report)
#
#=============================================================================================================================
from part1B import *
from copy import deepcopy
import random

LINE = '=' * 110


#=============================================================================================================================
#  Part A: verification with the example of Lecture 4
#=============================================================================================================================
def lecture_example():
    """Data of the example in Lecture 4: 3 airports, 10 flights, 15 itineraries and 17 given recapture rates."""
    #           flight: capacity
    capacity = {102: 108, 301: 144, 201: 144, 104: 108, 202: 108, 302: 108, 303: 144, 204: 108, 203: 108, 101: 108}
    #        itinerary: (demand, fare, flights)
    data     = {1: (90, 150, [102]),        2: (120, 170, [104]),       3: (70, 80, [202]),
                4: (100, 70, [204]),        5: (50, 50, [201, 302]),    6: (120, 120, [101]),
                7: (80, 100, [102, 201]),   8: (70, 100, [104, 203]),   9: (140, 140, [302]),
                10: (125, 80, [301, 202]),  11: (50, 150, [201]),       12: (180, 180, [203]),
                13: (30, 100, [202, 101]),  14: (75, 75, [301]),        15: (80, 80, [303])}
    #        (from, to): recapture rate
    b        = {(1, 2): 0.3, (2, 1): 0.1, (3, 4): 0.2, (4, 5): 0.2, (4, 3): 0.1, (3, 5): 0.1, (6, 7): 0.3, (7, 8): 0.2,
                (6, 8): 0.1, (9, 10): 0.2, (10, 9): 0.1, (11, 12): 0.4, (12, 13): 0.3, (11, 13): 0.2, (12, 11): 0.1,
                (14, 15): 0.2, (15, 14): 0.1}

    flights = {i: {'cap': capacity[i]} for i in capacity}
    itins   = {p: {'demand': data[p][0], 'fare': data[p][1], 'legs': data[p][2]} for p in data}
    for p in itins:
        b[p, FICT] = 1.0                                                       # spilling is always possible
    return flights, itins, b


def part_A():
    print('\n' + LINE + '\nPart A: verification with the example of Lecture 4\n' + LINE)
    flights, itins, b = lecture_example()

    # the slides show the solution of the RELAXED RMP, so we follow the iterations and solve the last RMP as an LP
    res = column_generation(flights, itins, b)
    model, t, cap_con, dem_con = solve_RMP(flights, itins, b, res['columns'], integer=False)

    print('Lecture 4: objective 46580 in iteration 1, columns (2,1), (3,4), (12,11) added, objective 45006 in iteration 2')
    print('Columns added by our code:', [c for c in res['columns'] if c[1] != FICT])
    print('Non-zero variables       :', {c: round(t[c].X, 1) for c in t if t[c].X > EPS})
    print('Non-zero pi              :', {i: round(v, 1) for i, v in res['pi'].items() if abs(v) > EPS})
    print('Non-zero sigma           :', {p: round(v, 1) for p, v in res['sigma'].items() if abs(v) > EPS})
    print(f"Integer solution of the final RMP: {res['objective']:.1f}")


#=============================================================================================================================
#  Part B: column generation versus the full model
#=============================================================================================================================
def basic_formulation(flights, itins, b):
    """Basic (not keypath) Passenger Mix Flow model of Lecture 4 slide 10, solved as an LP.
    x[p,r] = passengers of itinerary p that travel on itinerary r. It MAXIMISES the revenue of the passengers carried,
    so its optimum must be equal to (unconstrained revenue - lost revenue of the keypath model)."""
    model = Model('basicPMF')
    model.setParam('OutputFlag', 0)
    x, rate = {}, {}
    for p in itins:
        x[p, p]    = model.addVar(name=f'x({p},{p})')                          # passengers that stay on their itinerary
        rate[p, p] = 1.0
    for (p, r) in b:
        if r != FICT:
            x[p, r]    = model.addVar(name=f'x({p},{r})')                      # passengers recaptured from p on r
            rate[p, r] = b[p, r]
    model.setObjective(quicksum(itins[r]['fare'] * x[p, r] for (p, r) in x), GRB.MAXIMIZE)
    for i in flights:                                                         # capacity of every flight
        model.addConstr(quicksum(x[p, r] for (p, r) in x if i in itins[r]['legs']) <= flights[i]['cap'])
    for p in itins:                                                           # demand of every itinerary
        model.addConstr(quicksum(x[q, r] / rate[q, r] for (q, r) in x if q == p) <= itins[p]['demand'])
    model.optimize()
    return model.ObjVal


def part_B(flights, itins, b, res):
    print('\n' + LINE + '\nPart B: column generation versus the full model (all columns)\n' + LINE)
    all_columns = list(b)                                                     # 125 spill columns + all 326 recapture pairs
    revenue     = sum(itins[p]['fare'] * itins[p]['demand'] for p in itins)

    full_lp,  _,      _, _ = solve_RMP(flights, itins, b, all_columns, integer=False)
    full_int, full_t, _, _ = solve_RMP(flights, itins, b, all_columns, integer=True)
    pax_cg   = passenger_numbers(itins, b, res['t'])
    pax_full = passenger_numbers(itins, b, {c: full_t[c].X for c in all_columns})

    print('                                columns   LP relaxation   integer solution')
    print(f"Column generation (final RMP)   {len(res['columns']):7d}   {res['lp_objective']:13.2f}   {res['objective']:16.2f}")
    print(f"Full model                      {len(all_columns):7d}   {full_lp.ObjVal:13.2f}   {full_int.ObjVal:16.2f}")
    print(f"Integer solution: column generation - full model = {res['objective'] - full_int.ObjVal:.2f} EUR")
    print(f"Integer solution - LP bound = {res['objective'] - res['lp_objective']:.2f} EUR "
          f"({100 * (res['objective'] - res['lp_objective']) / res['lp_objective']:.4f}%)")
    print(f"Passengers spilled / recaptured: column generation {pax_cg['removed']:.0f} / {pax_cg['recaptured']:.1f}, "
          f"full model {pax_full['removed']:.0f} / {pax_full['recaptured']:.1f}")

    # ---------------- Same answer with the other formulation of the lecture? ----------------
    print(f"\nRevenue, keypath model (LP): {revenue - res['lp_objective']:.2f}   "
          f"basic formulation (LP): {basic_formulation(flights, itins, b):.2f}")

    # ---------------- Optimality conditions of the last relaxed RMP (Lecture 4, slide 35) ----------------
    # (1) no column outside the RMP has a negative reduced cost
    outside = [c for c in all_columns if c not in res['columns']]
    lowest  = min(reduced_cost(p, r, itins, b, res['pi'], res['sigma']) for (p, r) in outside)
    print(f"\nLowest reduced cost of the {len(outside)} columns that were never added: {max(lowest, 0) if lowest > -EPS else lowest:.2f}"
          f" (must be >= 0)")

    # (2) complementary slackness: pi > 0 only on full flights, sigma < 0 only if all passengers of p are removed
    model, t, _, _ = solve_RMP(flights, itins, b, res['columns'], integer=False)
    lp_t = {c: t[c].X for c in t}
    wrong_pi    = [i for i in flights if res['pi'][i] > EPS
                   and flight_load(flights, itins, b, lp_t, i) < flights[i]['cap'] - EPS]
    wrong_sigma = [p for p in itins if res['sigma'][p] < -EPS
                   and sum(lp_t[q, r] for (q, r) in lp_t if q == p) < itins[p]['demand'] - EPS]
    print(f"Flights with pi > 0 that are not full            : {len(wrong_pi)} (must be 0)")
    print(f"Itineraries with sigma < 0 that still have demand: {len(wrong_sigma)} (must be 0)")
    print(f"Flights with pi > 0: {sum(1 for i in flights if res['pi'][i] > EPS)} of {len(flights)}, "
          f"itineraries with sigma < 0: {sum(1 for p in itins if res['sigma'][p] < -EPS)} of {len(itins)}")

    # ---------------- Why are there so many solutions with the same revenue? ----------------
    # local fare of a flight = fare of the direct itinerary on that flight
    local = {itins[p]['legs'][0]: itins[p]['fare'] for p in itins if len(itins[p]['legs']) == 1}
    connecting = [p for p in itins if len(itins[p]['legs']) == 2]
    same_fare  = [p for p in connecting if itins[p]['fare'] == sum(local[i] for i in itins[p]['legs'])]
    pi_local   = [i for i in flights if abs(res['pi'][i] - local[i]) < EPS]
    print(f"\nConnecting itineraries with fare = sum of the two local fares: {len(same_fare)} of {len(connecting)}")
    print(f"Flights with pi = fare of the local itinerary              : {len(pi_local)} of {len(flights)}")


#=============================================================================================================================
#  Part C: check of the dual variables with one seat more or less
#=============================================================================================================================
def part_C(flights, itins, b, res):
    print('\n' + LINE + '\nPart C: dual variable pi versus the real effect of one seat (LP, all columns)\n' + LINE)
    print('  Flight       pi   saving with +1 seat   extra loss with -1 seat')
    for i in list(flights)[:5]:
        change = {}
        for seats in (+1, -1):
            test = deepcopy(flights)                                          # copy, so that the real data stay untouched
            test[i]['cap'] += seats
            model, _, _, _ = solve_RMP(test, itins, b, list(b), integer=False)
            change[seats] = model.ObjVal - res['lp_objective']
        print(f"  {i}  {res['pi'][i]:6.2f}  {-change[+1]:14.2f}  {change[-1]:20.2f}")

    # ---------------- The same check for a large change: 10% more or fewer seats on ALL flights ----------------
    # The duals predict a change of sum(pi_i * change of CAP_i). A dual is the value of ONE extra seat, so for a large
    # change it is only an estimate: the first extra seats go to the most valuable passengers, the later ones are worth less.
    predicted = sum(res['pi'][i] * (round(1.1 * flights[i]['cap']) - flights[i]['cap']) for i in flights)
    real = {}
    for factor in (1.1, 0.9):
        test = deepcopy(flights)
        for i in test:
            test[i]['cap'] = round(factor * test[i]['cap'])
        model, _, _, _ = solve_RMP(test, itins, b, list(b), integer=False)
        real[factor] = model.ObjVal - res['lp_objective']
    print(f"\n10% capacity on all flights: predicted by the duals {predicted:.0f} EUR, "
          f"real saving with +10%: {-real[1.1]:.0f} EUR, real extra loss with -10%: {real[0.9]:.0f} EUR")


#=============================================================================================================================
#  Part D: is the optimal passenger mix unique?
#=============================================================================================================================
def part_D(flights, itins, b, res):
    print('\n' + LINE + '\nPart D: the same integer RMP with the columns in a different order\n' + LINE)
    # The model does not change if the columns are given to Gurobi in another order. If the passenger numbers change
    # while the lost revenue stays the same, there is more than one optimal passenger mix.
    orders = {'as generated': list(res['columns']), 'reversed': list(reversed(res['columns']))}
    random.seed(1)                                                            # fixed seed: the same orders on every run
    for n in range(1, 9):
        shuffled = list(res['columns'])
        random.shuffle(shuffled)
        orders[f'random order {n}'] = shuffled

    print('Order of the columns   lost revenue   spilled   recaptured   not transported')
    spilled, lost = [], []
    for name, columns in orders.items():
        model, t, _, _ = solve_RMP(flights, itins, b, columns, integer=True)
        pax = passenger_numbers(itins, b, {c: t[c].X for c in columns})
        spilled.append(pax['removed'])
        lost.append(pax['lost'])
        print(f"{name:20s}   {model.ObjVal:12.2f}   {pax['removed']:7.0f}   {pax['recaptured']:10.1f}   {pax['lost']:15.1f}")
    print(f"Spilled between {min(spilled):.0f} and {max(spilled):.0f}, "
          f"not transported between {min(lost):.1f} and {max(lost):.1f}, always with the same lost revenue")


#=============================================================================================================================
#  Part E: sensitivity analysis
#=============================================================================================================================
def recapture_variant(flights, itins, variant):
    """Recapture rates for another reading of the rules of the assignment."""
    b = {}
    for p in itins:
        for r in itins:
            if p == r or itins[p]['origin'] != itins[r]['origin'] or itins[p]['destination'] != itins[r]['destination']:
                continue
            shift    = abs(itins[r]['dep'] - itins[p]['dep'])
            increase = itins[r]['time'] - itins[p]['time']
            if variant == 'airborne':                    # "total flight" = time in the aircraft only, no connection time
                airborne = {q: sum(flights[i]['arr'] - flights[i]['dep'] for i in itins[q]['legs']) for q in (p, r)}
                increase = airborne[r] - airborne[p]

            if variant == 'cumulative':                  # > 3 h gets the 10% of the 1-3 h rule AND the extra 20%
                refuse = 0.10 + (0.10 if shift >= 60 else 0) + (0.20 if shift > 180 else 0) + (0.30 if increase > 120 else 0)
                b[p, r] = round(1 - refuse, 2)
            elif variant == 'multiplicative':            # every rule removes its share of the passengers that are left
                b[p, r] = 0.9 * (0.9 if 60 <= shift <= 180 else 1) * (0.8 if shift > 180 else 1) * (0.7 if increase > 120 else 1)
            elif variant == 'strict':                    # a shift of exactly 1 hour does not count as "1 to 3 hours"
                refuse = 0.10 + (0.10 if 60 < shift <= 180 else 0) + (0.20 if shift > 180 else 0) + (0.30 if increase > 120 else 0)
                b[p, r] = round(1 - refuse, 2)
            else:                                        # 'airborne': the base rules with the other travel time
                refuse = 0.10 + (0.10 if 60 <= shift <= 180 else 0) + (0.20 if shift > 180 else 0) + (0.30 if increase > 120 else 0)
                b[p, r] = round(1 - refuse, 2)
    for p in itins:
        b[p, FICT] = 1.0
    return b


def part_E(flights, itins, b):
    print('\n' + LINE + '\nPart E: sensitivity analysis\n' + LINE)

    # every scenario is a tuple (name, flights, itineraries, recapture rates)
    scenarios = [('Base case', flights, itins, b)]

    # ---- recapture rules ----
    no_recapture = {c: (1.0 if c[1] == FICT else 0.0) for c in b}             # nobody accepts another itinerary
    scenarios.append(('No recapture (b = 0)', flights, itins, no_recapture))
    for factor in (0.8, 1.1):                                                 # all recapture rates 20% lower / 10% higher
        scaled = {c: (1.0 if c[1] == FICT else min(1.0, factor * b[c])) for c in b}
        scenarios.append((f'Recapture rates x{factor}', flights, itins, scaled))
    scenarios.append(('Rules cumulative (>3h: -30%)', flights, itins, recapture_variant(flights, itins, 'cumulative')))
    scenarios.append(('Rules multiplicative',         flights, itins, recapture_variant(flights, itins, 'multiplicative')))
    scenarios.append(('Shift of exactly 1h not counted', flights, itins, recapture_variant(flights, itins, 'strict')))
    scenarios.append(('Travel time without connection', flights, itins, recapture_variant(flights, itins, 'airborne')))

    # ---- capacity of all flights ----
    for factor in (0.9, 1.1):
        test = deepcopy(flights)
        for i in test:
            test[i]['cap'] = round(factor * test[i]['cap'])
        scenarios.append((f'Capacity x{factor}', test, itins, b))

    # ---- demand of all itineraries ----
    for factor in (0.9, 1.1):
        test = deepcopy(itins)
        for p in test:
            test[p]['demand'] = round(factor * test[p]['demand'])
        scenarios.append((f'Demand x{factor}', flights, test, b))

    # only quantities that are the same for every optimal solution are printed (not the passenger numbers, see Part D)
    base = None
    print(f"{'Scenario':32s} {'LP':>11s} {'Integer':>11s} {'Gap %':>7s} {'Revenue':>10s} {'Change %':>9s} {'Cols':>5s} {'Iter':>4s}")
    for name, fl, it, bb in scenarios:
        res = column_generation(fl, it, bb, show=False)
        rev = sum(it[p]['fare'] * it[p]['demand'] for p in it) - res['objective']
        gap = 100 * abs(res['objective'] - res['lp_objective']) / res['lp_objective']
        if base is None:
            base = rev                                                        # the first scenario is the base case
        print(f"{name:32s} {res['lp_objective']:11.1f} {res['objective']:11.1f} {gap:7.4f} {rev:10.1f} "
              f"{100 * (rev - base) / base:+9.2f} {len(res['columns']):5d} {res['iterations']:4d}")


#=============================================================================================================================
#  Part F: number of columns added per iteration
#=============================================================================================================================
def part_F(flights, itins, b):
    print('\n' + LINE + '\nPart F: number of columns added per iteration\n' + LINE)
    print('Columns per iteration   iterations   final columns   LP relaxation   integer solution')
    runs = {}
    for max_new in (None, 20, 5, 1):                                          # None = all columns with negative reduced cost
        res = column_generation(flights, itins, b, show=False, max_new=max_new)
        runs[max_new] = res
        print(f"{'all' if max_new is None else max_new:>21}   {res['iterations']:10d}   {len(res['columns']):13d}   "
              f"{res['lp_objective']:13.2f}   {res['objective']:16.2f}")
    plot_convergence(runs)


def plot_convergence(runs):
    """Figure for the report: lost revenue of the relaxed RMP per iteration, for the four strategies of Part F."""
    import matplotlib.pyplot as plt
    colors  = {None: '#2a78d6', 20: '#f47230', 5: '#1baf7a', 1: '#eda100'}    # one fixed colour per strategy
    markers = {None: 'o', 20: 's', 5: '^', 1: 'D'}
    names   = {None: 'all columns', 20: 'best 20', 5: 'best 5', 1: 'best 1'}

    fig, ax = plt.subplots(figsize=(5.4, 2.8))
    optimum = runs[None]['lp_objective'] / 1000
    ax.axhline(optimum, color='#898781', lw=0.8,                              # LP optimum that every strategy must reach
               label=f'LP optimum: {optimum:,.1f}')
    for max_new, res in runs.items():
        its  = [h[0] for h in res['history']]                                 # iteration number
        lost = [h[2] / 1000 for h in res['history']]                          # lost revenue of the relaxed RMP [1000 EUR]
        ax.plot(its, lost, color=colors[max_new], lw=1.8, marker=markers[max_new], ms=3 if max_new == 1 else 4.5,
                label=f"{names[max_new]}: {res['iterations']} iterations, {len(res['columns'])} columns")
        ax.annotate(names[max_new], (its[-1], lost[-1]), xytext=(0, -11), textcoords='offset points',
                    ha='center', fontsize=7, color='#0b0b0b')               # direct label at the end of the line
    ax.set_xscale('log')
    ax.set_xticks([1, 2, 5, 10, 20, 44])
    ax.set_xticklabels(['1', '2', '5', '10', '20', '44'])
    ax.set_xlim(0.9, 60)
    ax.set_ylim(optimum - 14, 1262)
    ax.set_xlabel('Iteration (log scale)', fontsize=8)
    ax.set_ylabel('Lost revenue, relaxed RMP [1000 EUR]', fontsize=8)
    ax.set_title('Convergence of the column generation', fontsize=9.5, loc='left')
    ax.legend(frameon=False, fontsize=7, loc='upper right', title='Columns added per iteration', title_fontsize=7)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    ax.grid(axis='y', color='#e1e0d9', lw=0.5)
    ax.tick_params(labelsize=7.5)
    fig.tight_layout()
    fig.savefig('pmf_convergence.png', dpi=300, bbox_inches='tight')
    plt.close('all')
    print('Figure saved: pmf_convergence.png')


#=============================================================================================================================
#  Main
#=============================================================================================================================
if __name__ == '__main__':
    part_A()

    flights, itins = read_data(FILE)
    b              = recapture_rates(itins)
    print('\n' + LINE + '\nBase case (Group 17 data)\n' + LINE)
    results = column_generation(flights, itins, b)

    part_B(flights, itins, b, results)
    part_C(flights, itins, b, results)
    part_D(flights, itins, b, results)
    part_E(flights, itins, b)
    part_F(flights, itins, b)
