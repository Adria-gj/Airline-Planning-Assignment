# #=============================================================================================================================
# # AE4423 Airline Planning & Optimisation - Assignment Part 1, Question 1A
# # Network & Fleet Development (route-based hub-and-spoke model with triangular routes and electric aircraft)
# # Group 17 - Southern Star (hub: Madrid)
# # Names / student IDs: ...
# #=============================================================================================================================
from gurobipy import *
from openpyxl import *
from time import *
from math import *
from itertools import permutations


#=============================================================================================================================
#  Parameters (Appendices A, B, D)
#=============================================================================================================================
LF        = 0.8      # maximum average load factor
FUEL      = 1.42     # fuel price [EUR/gallon]
ENERGY    = 0.07     # energy price [EUR/kWh]
DAYS      = 7        # one week of operations
PATTERN_STEP = 0.25   # [h] rotation times are rounded UP to this step in the daily block-time patterns

#              speed seats TAT charge range runway lease   CX    CT    CF   battery BT  electric
AC_DATA = {1: (550,  45,   25,  0,    1500, 1400,  15000,  300,  750, 1.0,     0,  12, False),
           2: (820,  70,   35,  0,    3300, 1600,  34000,  600,  775, 2.0,     0,  12, False),
           3: (850, 150,   45,  0,    6300, 1800,  80000, 1250, 1400, 3.75,    0,  10, False),
           4: (350,  20,   20, 20,     400,  750,  10000,   90,  750, 0.0,  2130,   9, True),
           5: (480,  48,   25, 45,    1000,  950,  16000,  120,  750, 0.0,  8216,   9, True)}


#=============================================================================================================================
#  Classes for airports, aircraft types and routes
#=============================================================================================================================
class Airport:
    def __init__(self, code, lat, lon, runway, slots):
        self.code   = code
        self.lat    = lat
        self.lon    = lon
        self.runway = runway
        self.slots  = slots          # weekly landing slots (None = unlimited, hub)

class Aircraft:
    def __init__(self, k, data):
        (self.speed, self.seats, self.TAT, self.charge, self.range, self.runway, self.lease,
         self.CX, self.CT, self.CF, self.battery, self.BT, self.electric) = data
        self.id = k

class Route:
    def __init__(self, nodes):
        self.nodes  = nodes                              # [H,i,H] or [H,i,j,H]
        self.legs   = list(zip(nodes[:-1], nodes[1:]))   # [(H,i),(i,H)] or [(H,i),(i,j),(j,H)]
        self.spokes = nodes[1:-1]                        # airports where the route lands (uses slots)
        self.cost   = {}                                 # cost per rotation for each aircraft type
        self.time   = {}                                 # time per rotation for each aircraft type
        self.types  = []                                 # aircraft types that can fly this route

    def name(self):
        return '-'.join(self.nodes)

    def legs_used(self, origin, destination):
        """Indices of the legs a passenger uses travelling origin -> destination on this route.
        The hub appears at the start AND the end: as an origin we use the start, as a destination the end."""
        a = 0 if origin == self.nodes[0] else self.nodes.index(origin)
        b = len(self.nodes) - 1 if destination == self.nodes[-1] else self.nodes.index(destination)
        return list(range(a, b)) if a < b else []


#=============================================================================================================================
#  Auxiliary functions
#=============================================================================================================================
def distance(A, B):
    """Great-circle distance in km (Appendix C)."""
    p1, p2, l1, l2 = radians(A.lat), radians(B.lat), radians(A.lon), radians(B.lon)
    return 6371 * 2 * asin(sqrt(sin((p1 - p2) / 2)**2 + cos(p1) * cos(p2) * sin((l1 - l2) / 2)**2))


def read_data(file):
    """Read hub, airports and weekly demand from the group Excel file."""
    wb   = load_workbook(file, data_only=True)
    rows = [r for r in wb.active.iter_rows(values_only=True) if any(c is not None for c in r)]

    cities, codes = rows[2][2:], rows[3][2:]
    hub = codes[cities.index(rows[1][2])]                # hub city given in row 2 ('Madrid')

    Airports = {}
    for n, c in enumerate(codes):
        slots = None if c == hub else int(rows[7][2 + n])
        Airports[c] = Airport(c, rows[4][2 + n], rows[5][2 + n], rows[6][2 + n], slots)

    q = {}
    for r in rows[9:9 + len(codes)]:
        for n, dest in enumerate(codes):
            q[r[1], dest] = r[2 + n]
    return hub, Airports, q


def leg_cost(ac, i, j, d, hub):
    """Operating cost of one flight leg (Appendix B). 30% discount on CX, CT, CF if the leg touches the hub."""
    cost   = ac.CX + ac.CT * d[i, j] / ac.speed + ac.CF * FUEL / 1.5 * d[i, j]
    energy = ENERGY * ac.battery * d[i, j] / ac.range if ac.electric else 0
    return (0.7 * cost if hub in (i, j) else cost) + energy


def leg_time(ac, i, j, d, hub):
    """Flight time + turnaround at arrival [h]. Kerosene: TAT x1.5 into the hub. Electric: + charging time at the hub."""
    if ac.electric:
        tat = ac.TAT + (ac.charge if j == hub else 0)
    else:
        tat = ac.TAT * (1.5 if j == hub else 1)
    return d[i, j] / ac.speed + tat / 60


def generate_routes(hub, Airports, Aircrafts, d):
    """Task 1: all H-i-H and H-i-j-H routes, and the aircraft types that can fly each of them."""
    spokes = [a for a in Airports if a != hub]
    all_routes = [Route([hub, i, hub]) for i in spokes] + \
                 [Route([hub, i, j, hub]) for i, j in permutations(spokes, 2)]

    Routes = []
    for r in all_routes:
        for k, ac in Aircrafts.items():
            if ac.electric:                                     # electric: whole rotation on one charge
                range_ok = sum(d[a, b] for a, b in r.legs) <= ac.range
            else:                                               # kerosene: every leg within range
                range_ok = max(d[a, b] for a, b in r.legs) <= ac.range
            runway_ok = all(Airports[s].runway >= ac.runway for s in r.spokes)
            time      = sum(leg_time(ac, a, b, d, hub) for a, b in r.legs)
            time_ok   = time <= ac.BT                            # one rotation fits in one day of block time
            if range_ok and runway_ok and time_ok:
                r.types.append(k)
                r.time[k] = time
                r.cost[k] = sum(leg_cost(ac, a, b, d, hub) for a, b in r.legs)
        if r.types:
            Routes.append(r)
    return Routes


def generate_patterns(Routes, Aircrafts):
    """Daily block-time patterns (cutting-stock formulation). Rotation times are rounded UP to PATTERN_STEP hours, so every
    pattern is truly feasible. A pattern is a multiset of rotation-time classes that fits in one aircraft-day (BT hours).
    Only maximal patterns are generated: unused capacity inside a pattern is harmless."""
    size = {(r, k): ceil(Routes[r].time[k] / PATTERN_STEP - 1e-9) for r in range(len(Routes)) for k in Routes[r].types}
    patterns = {}
    for k, ac in Aircrafts.items():
        cap     = round(ac.BT / PATTERN_STEP)
        classes = sorted({c for (r, kk), c in size.items() if kk == k})
        patterns[k] = []

        def extend(start, left, pat):
            for n in range(start, len(classes)):
                if classes[n] > left:
                    break                                           # classes are sorted: none of the rest fits
                pat[classes[n]] = pat.get(classes[n], 0) + 1
                extend(n, left - classes[n], pat)
                pat[classes[n]] -= 1
                if pat[classes[n]] == 0:
                    del pat[classes[n]]
            if pat and left < classes[0]:                           # maximal: not even the shortest rotation still fits
                patterns[k].append(dict(pat))

        if classes:
            extend(0, cap, {})
    return patterns, size


def check_model_status(model):
    status = model.status
    if status != GRB.Status.OPTIMAL:
        if status == GRB.Status.INFEASIBLE:
            print('The model is infeasible; computing IIS')
            model.computeIIS()
            for c in model.getConstrs():
                if c.IISConstr:
                    print(c.constrName)
            exit(0)
        print('Optimization was stopped with status', status)

def print_route_counts(Routes,Aircrafts):
    print("Feasible routes by aircraft type:")
    for k in Aircrafts:
        direct = sum(1 for r in Routes if len(r.nodes) == 3 and k in r.types)
        triangular = sum(1 for r in Routes if len(r.nodes) == 4 and k in r.types)
        print(f'  AC{k:<7} {direct:>10} {triangular:>12} {direct + triangular:>10}')

    direct_total = sum(1 for r in Routes if len(r.nodes) ==3)
    triangular_total = sum(1 for r in Routes if len(r.nodes) ==4)

    print(f'  {"Unique routes":<10} {direct_total:>10} {triangular_total:>12} {len(Routes):>10}')
    print(f'\nTotal routes with at least one feasible aircraft: {len(Routes)}')


#=============================================================================================================================
#  Optimization of the model through Gurobi
#=============================================================================================================================
def Network_Fleet_Problem(hub, Airports, Aircrafts, Routes, q, d, Y):

    model  = Model("Network_Fleet")
    spokes = [a for a in Airports if a != hub]
    R      = range(len(Routes))

    # ---------------- Decision variables ----------------
    z  = {}   # z[r,k]      weekly frequency of route r with aircraft type k              (integer)
    AC = {}   # AC[k]       number of aircraft of type k leased                           (integer)
    x  = {}   # x[i,j,r]    passengers i->j on route r without connecting at the hub
    w  = {}   # w[i,j]      passengers i->j connecting at the hub (as in Lecture 3)
    wi = {}   # wi[i,j,r]   connecting passengers i->j flying their first flight (i->hub) on route r
    wo = {}   # wo[i,j,r]   connecting passengers i->j flying their second flight (hub->j) on route r

    for k in Aircrafts:
        AC[k] = model.addVar(vtype=GRB.INTEGER, name=f'AC({k})')
    for r in R:
        for k in Routes[r].types:
            z[r, k] = model.addVar(vtype=GRB.INTEGER, name=f'z({Routes[r].name()},{k})')

    for r in R:
        stops = list(dict.fromkeys(Routes[r].nodes))       # unique airports of the route (hub only once)
        for i in stops:
            for j in stops:
                if i != j and q[i, j] > 0 and Routes[r].legs_used(i, j):
                    x[i, j, r] = model.addVar(name=f'x({i},{j},{r})')

    for i in spokes:
        for j in spokes:
            if i != j and q[i, j] > 0:
                w[i, j] = model.addVar(name=f'w({i},{j})')
                for r in R:
                    if i in Routes[r].spokes:
                        wi[i, j, r] = model.addVar(name=f'wi({i},{j},{r})')
                    if j in Routes[r].spokes:
                        wo[i, j, r] = model.addVar(name=f'wo({i},{j},{r})')
    model.update()

    # ---------------- Objective: maximise weekly profit ----------------
    revenue  = quicksum(Y[i, j] * d[i, j] * x[i, j, r] for (i, j, r) in x) \
             + quicksum(0.8 * Y[i, j] * d[i, j] * w[i, j] for (i, j) in w)        # transfer pax pay 20% less
    op_costs = quicksum(Routes[r].cost[k] * z[r, k] for (r, k) in z)
    leasing  = quicksum(Aircrafts[k].lease * AC[k] for k in Aircrafts)
    model.setObjective(revenue - op_costs - leasing, GRB.MAXIMIZE)

    # ---------------- C1: demand ----------------
    for (i, j) in q:
        if i != j and q[i, j] > 0:
            model.addConstr(quicksum(x[i, j, r] for r in R if (i, j, r) in x)
                            + (w[i, j] if (i, j) in w else 0) <= q[i, j], name=f'Demand({i},{j})')

    # ---------------- C1*: every connecting passenger flies one flight into and one flight out of the hub --------------
    for (i, j) in w:
        model.addConstr(quicksum(wi[i, j, r] for r in R if (i, j, r) in wi) == w[i, j], name=f'TransferIn({i},{j})')
        model.addConstr(quicksum(wo[i, j, r] for r in R if (i, j, r) in wo) == w[i, j], name=f'TransferOut({i},{j})')

    # ---------------- C2: capacity on every leg of every route ----------------
    for r in R:
        route = Routes[r]
        seats = quicksum(Aircrafts[k].seats * LF * z[r, k] for k in route.types)
        for l, (a, b) in enumerate(route.legs):
            pax  = quicksum(x[i, j, s] for (i, j, s) in x  if s == r and l in route.legs_used(i, j))
            pax += quicksum(wi[i, j, s] for (i, j, s) in wi if s == r and l in route.legs_used(i, hub))
            pax += quicksum(wo[i, j, s] for (i, j, s) in wo if s == r and l in route.legs_used(hub, j))
            model.addConstr(pax <= seats, name=f'Capacity({route.name()},{a}-{b})')

    # ---------------- C3: flow balance -> not needed, every rotation starts and ends at the hub ----------------

    # ---------------- C4: aircraft productivity, DAILY block time (pattern / cutting-stock formulation) ----------------
    # lam[k,p] = number of aircraft-days of type k flown with daily pattern p (a set of rotations that fits in one day of BT).
    # Every aircraft flies one pattern per day, so 7*AC[k] aircraft-days are available per week, and the rotations of every
    # (rounded) time class must be covered by the chosen patterns. This replaces the weekly block-hour budget.
    patterns, size = generate_patterns(Routes, Aircrafts)
    lam = {}
    for k in Aircrafts:
        for p in range(len(patterns[k])):
            lam[k, p] = model.addVar(vtype=GRB.INTEGER, name=f'lam({k},{p})')
    model.update()
    for k, ac in Aircrafts.items():
        model.addConstr(quicksum(lam[k, p] for p in range(len(patterns[k]))) <= DAYS * AC[k], name=f'AircraftDays({k})')
        by_class = {}
        for r in R:
            if (r, k) in z:
                by_class.setdefault(size[r, k], []).append(z[r, k])
        for c, zs in by_class.items():
            model.addConstr(quicksum(zs) <= quicksum(pat[c] * lam[k, p] for p, pat in enumerate(patterns[k]) if c in pat),
                            name=f'Patterns({k},{c})')

    # ---------------- C5: range & runway -> handled in generate_routes (z only exists for feasible routes) --------------

    # ---------------- C6: weekly landing slots at the spokes ----------------
    for s in spokes:
        model.addConstr(quicksum(z[r, k] for (r, k) in z if s in Routes[r].spokes)
                        <= Airports[s].slots, name=f'Slots({s})')

    model.setParam("LogFile", 'log_file')
    model.setParam("TimeLimit", 900)
    model.update()
    model.write("NetworkFleet_Model.lp")
    model.optimize()

    check_model_status(model)
    print_model_result(model, hub, Airports, Aircrafts, Routes, z, AC, x, wi, wo, w, q, d, Y, lam, patterns)
    plot_results(hub, Airports, Aircrafts, Routes, z)


#=============================================================================================================================
#  KPIs (Task 5)
#=============================================================================================================================
def compute_kpis(hub, Airports, Aircrafts, Routes, z, AC, x, wi, wo, w, q, d, Y):
    """KPIs of the solved model: revenue, costs, passengers, spill, ASK/RPK, RASK/CASK, utilisation per aircraft type."""
    kpi = {}
    kpi['rev_direct']   = sum(Y[i, j] * d[i, j] * x[i, j, r].X for (i, j, r) in x)
    kpi['rev_transfer'] = sum(0.8 * Y[i, j] * d[i, j] * w[i, j].X for (i, j) in w)
    kpi['op_costs']     = sum(Routes[r].cost[k] * z[r, k].X for (r, k) in z)
    kpi['leasing']      = sum(Aircrafts[k].lease * round(AC[k].X) for k in Aircrafts)
    kpi['pax_direct']   = sum(v.X for v in x.values())
    kpi['pax_transfer'] = sum(v.X for v in w.values())
    kpi['demand']       = sum(v for (i, j), v in q.items() if i != j)
    kpi['spilled']      = kpi['demand'] - kpi['pax_direct'] - kpi['pax_transfer']

    # per aircraft type: rotations, block hours (incl. turnaround/charging), air hours, ASK, RPK
    by_type = {k: dict(rotations=0, block_h=0.0, air_h=0.0, ASK=0.0, RPK=0.0) for k in Aircrafts}
    network, flights, km_flown = [], 0, 0.0
    for (r, k), var in z.items():
        f = round(var.X)
        if f < 1:
            continue
        route, ac = Routes[r], Aircrafts[k]
        seats = sum(Aircrafts[kk].seats * z[r, kk].X for kk in route.types)   # seats on the route (all types)
        share = ac.seats * f / seats                                          # share of the passengers carried by type k
        lf = []
        for l, (a, b) in enumerate(route.legs):
            pax  = sum(x[i, j, s].X for (i, j, s) in x  if s == r and l in route.legs_used(i, j))
            pax += sum(wi[i, j, s].X for (i, j, s) in wi if s == r and l in route.legs_used(i, hub))
            pax += sum(wo[i, j, s].X for (i, j, s) in wo if s == r and l in route.legs_used(hub, j))
            lf.append(pax / seats)
            by_type[k]['ASK']   += ac.seats * f * d[a, b]
            by_type[k]['RPK']   += pax * share * d[a, b]
            by_type[k]['air_h'] += f * d[a, b] / ac.speed
            km_flown            += f * d[a, b]
        flights += f * len(route.legs)
        by_type[k]['rotations'] += f
        by_type[k]['block_h']   += route.time[k] * f
        network.append((route.name(), k, f, lf))

    for k, t in by_type.items():
        n = round(AC[k].X)
        t['aircraft']        = n
        t['block_h_per_day'] = t['block_h'] / (DAYS * n) if n else 0
        t['air_h_per_day']   = t['air_h'] / (DAYS * n) if n else 0
        t['utilisation']     = t['block_h'] / (Aircrafts[k].BT * DAYS * n) if n else 0
        t['LF']              = t['RPK'] / t['ASK'] if t['ASK'] else 0

    revenue = kpi['rev_direct'] + kpi['rev_transfer']
    ASK = sum(t['ASK'] for t in by_type.values())
    RPK = sum(t['RPK'] for t in by_type.values())
    kpi['revenue']        = revenue
    kpi['profit']         = revenue - kpi['op_costs'] - kpi['leasing']
    kpi['captured']       = 1 - kpi['spilled'] / kpi['demand'] if kpi['demand'] else 0
    kpi['transfer_share'] = kpi['pax_transfer'] / (kpi['pax_direct'] + kpi['pax_transfer']) \
                            if kpi['pax_direct'] + kpi['pax_transfer'] else 0
    kpi['ASK'], kpi['RPK'] = ASK, RPK
    kpi['LF']             = RPK / ASK if ASK else 0                           # network load factor
    kpi['RASK']           = revenue / ASK if ASK else 0                       # [EUR/ASK-km]
    kpi['CASK']           = (kpi['op_costs'] + kpi['leasing']) / ASK if ASK else 0
    kpi['yield']          = revenue / RPK if RPK else 0                       # [EUR/RPK]
    kpi['flights']        = flights
    kpi['avg_stage_km']   = km_flown / flights if flights else 0
    kpi['elec_rotations'] = sum(by_type[k]['rotations'] for k in Aircrafts if Aircrafts[k].electric)
    kpi['elec_ASK_share'] = sum(by_type[k]['ASK'] for k in Aircrafts if Aircrafts[k].electric) / ASK if ASK else 0
    kpi['by_type'], kpi['network'] = by_type, network
    return kpi


#=============================================================================================================================
#  Print results (Task 5)
#=============================================================================================================================
def print_model_result(model, hub, Airports, Aircrafts, Routes, z, AC, x, wi, wo, w, q, d, Y, lam, patterns):
    kpi = compute_kpis(hub, Airports, Aircrafts, Routes, z, AC, x, wi, wo, w, q, d, Y)
    if abs(kpi['profit'] - model.ObjVal) > 1e-4 * max(1, abs(model.ObjVal)):
        print('WARNING: KPI profit %.2f differs from the model objective %.2f' % (kpi['profit'], model.ObjVal))

    print('\n================ RESULTS ================')
    print('Weekly profit      = %10.0f EUR   (MIP gap %.4f%%)' % (model.ObjVal, 100 * model.MIPGap))
    print('  Revenue direct   = %10.0f EUR' % kpi['rev_direct'])
    print('  Revenue transfer = %10.0f EUR' % kpi['rev_transfer'])
    print('  Operating costs  = %10.0f EUR' % kpi['op_costs'])
    print('  Leasing costs    = %10.0f EUR' % kpi['leasing'])
    print('Passengers/week: direct %.0f, transfer %.0f (%.1f%% transfer)' %
          (kpi['pax_direct'], kpi['pax_transfer'], 100 * kpi['transfer_share']))
    print('Demand %.0f, spilled %.0f (%.1f%% of demand captured)' %
          (kpi['demand'], kpi['spilled'], 100 * kpi['captured']))
    print('Network: LF %.1f%%, RASK %.4f, CASK %.4f EUR/ASK-km, yield %.4f EUR/RPK, avg stage length %.0f km, %d flights/week' %
          (100 * kpi['LF'], kpi['RASK'], kpi['CASK'], kpi['yield'], kpi['avg_stage_km'], kpi['flights']))
    print('Electric aircraft: %d rotations/week, %.1f%% of ASK' % (kpi['elec_rotations'], 100 * kpi['elec_ASK_share']))

    print('\nFleet (block h/day includes turnaround and charging, air h/day is flight time only):')
    for k, t in kpi['by_type'].items():
        if t['aircraft'] > 0:
            print(f'  AC{k}: {t["aircraft"]} aircraft, {t["rotations"]} rotations/week, '
                  f'{t["block_h_per_day"]:.1f} block h/day ({t["utilisation"] * 100:.1f}% of block time), '
                  f'{t["air_h_per_day"]:.1f} air h/day, LF {t["LF"] * 100:.1f}%')

    print('\nDaily patterns (rotation times in hours, flown on this many aircraft-days per week):')
    for k in Aircrafts:
        used = [(p, round(lam[k, p].X)) for p in range(len(patterns[k])) if round(lam[k, p].X) > 0]
        if used:
            print(f'  AC{k}: {sum(n for p, n in used)} of {DAYS * round(AC[k].X)} aircraft-days used')
            for p, n in used:
                times = sorted((c * PATTERN_STEP for c, cnt in patterns[k][p].items() for _ in range(cnt)), reverse=True)
                print(f'     {n} x [{", ".join(f"{t:.2f}" for t in times)}]')

    print('\nNetwork (route, aircraft, rotations/week, load factor per leg):')
    for name, k, f, lf in kpi['network']:
        print(f'  {name:<24} AC{k}  {f:2d}/week   LF {", ".join(f"{v * 100:.0f}%" for v in lf)}')

    print('\nSlot usage (used/available):')
    for s, A in Airports.items():
        if s != hub:
            used = sum(z[r, k].X for (r, k) in z if s in Routes[r].spokes)
            print(f'  {s}: {used:.0f}/{A.slots}')


#=============================================================================================================================
#  Figures for the report (network map + slot usage)
#=============================================================================================================================
def plot_results(hub, Airports, Aircrafts, Routes, z):
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    INK, MUTED, TRACK, BAR = '#0b0b0b', '#898781', '#e1e0d9', '#2a78d6'    # BAR: colour of the slot-usage bars
    # frequency classes -> clearly different colours (+ slightly thicker lines for more flights)
    BINS        = [(1, 1, '1 flight'), (2, 2, '2 flights'), (3, 4, '3-4 flights'), (5, 999, '5+ flights')]
    FREQ_COLORS = ['#eda100', '#008300', '#2a78d6', '#e34948']   # yellow, green, blue, red
    WIDTHS      = [1.8, 2.5, 3.2, 3.9]
    STYLES      = {1: ':', 2: '-', 3: '--', 4: '-.', 5: (0, (1, 1))}     # line style = aircraft type

    def freq_class(f):
        for n, (lo, hi, _) in enumerate(BINS):
            if lo <= f <= hi:
                return n

    # weekly one-way flights on every link (undirected) per aircraft type
    links = {}
    for (r, k), var in z.items():
        f = round(var.X)
        if f > 0:
            for a, b in Routes[r].legs:
                key = (tuple(sorted((a, b))), k)
                links[key] = links.get(key, 0) + f

    # ---------------- Figure 1: network map ----------------
    c = cos(radians(Airports[hub].lat))                       # simple equirectangular projection around the hub
    X = {a: A.lon * c for a, A in Airports.items()}
    Yp = {a: A.lat for a, A in Airports.items()}
    served = {a for (pair, k) in links for a in pair}

    fig, ax = plt.subplots(figsize=(9.5, 7.5))
    types_on_link = {}
    for (pair, k) in links:
        types_on_link.setdefault(pair, []).append(k)
    for (pair, k), f in sorted(links.items(), key=lambda t: t[1]):      # busiest links drawn on top
        a, b = pair
        n, idx = len(types_on_link[pair]), sorted(types_on_link[pair]).index(k)
        dx, dy = X[b] - X[a], Yp[b] - Yp[a]
        L = sqrt(dx**2 + dy**2)
        off = (idx - (n - 1) / 2) * 0.25                       # small sideways offset if several types share a link
        ox, oy = -dy / L * off, dx / L * off
        ax.plot([X[a] + ox, X[b] + ox], [Yp[a] + oy, Yp[b] + oy], color=FREQ_COLORS[freq_class(f)],
                lw=WIDTHS[freq_class(f)], ls=STYLES[k], solid_capstyle='round', zorder=1)

    for a in Airports:
        if a == hub:
            ax.scatter(X[a], Yp[a], s=160, marker='s', color=INK, zorder=3)
        elif a in served:
            ax.scatter(X[a], Yp[a], s=45, color=INK, edgecolor='white', linewidth=1.5, zorder=3)
        else:
            ax.scatter(X[a], Yp[a], s=45, facecolor='white', edgecolor=MUTED, linewidth=1.2, zorder=3)
        ax.annotate(a, (X[a], Yp[a]), xytext=(-14, -22) if a == hub else (5, 4), textcoords='offset points', fontsize=8,
                    color=INK if (a in served or a == hub) else MUTED)

    used_bins = sorted({freq_class(f) for f in links.values()})
    handles  = [Line2D([], [], color=FREQ_COLORS[n], lw=WIDTHS[n], label=f'{BINS[n][2]}/week') for n in used_bins]
    handles += [Line2D([], [], color=INK, lw=1.8, ls=STYLES[k], label=f'AC{k}') for k in sorted({k for (_, k) in links})]
    handles += [Line2D([], [], marker='o', ls='', markerfacecolor='white', markeredgecolor=MUTED, label='Not served')]
    ax.legend(handles=handles, loc='center left', bbox_to_anchor=(1.0, 0.5), frameon=False, fontsize=8)
    ax.set_title('Southern Star network (weekly one-way flights per link)', fontsize=11, color=INK, loc='left')
    ax.set_aspect('equal')
    ax.axis('off')
    fig.tight_layout()
    fig.savefig('network_map.png', dpi=300, bbox_inches='tight')

    # ---------------- Figure 2: slot usage per spoke ----------------
    spokes = sorted([a for a in Airports if a != hub], key=lambda a: Airports[a].slots)
    used = {s: sum(var.X for (r, k), var in z.items() if s in Routes[r].spokes) for s in spokes}

    fig, ax = plt.subplots(figsize=(7, 6))
    yy = range(len(spokes))
    ax.barh(yy, [Airports[s].slots for s in spokes], height=0.6, color=TRACK, label='Available')
    ax.barh(yy, [used[s] for s in spokes], height=0.6, color=BAR, label='Used')
    for i, s in enumerate(spokes):
        full = round(used[s]) >= Airports[s].slots
        ax.text(Airports[s].slots + 0.2, i, f'{used[s]:.0f}/{Airports[s].slots}' + ('  full' if full else ''),
                va='center', fontsize=8, color=INK if full else MUTED)
    ax.set_yticks(list(yy))
    ax.set_yticklabels(spokes, fontsize=8)
    ax.set_xlabel('Weekly landing slots', fontsize=9, color=INK)
    ax.set_title('Slot usage per spoke airport', fontsize=11, color=INK, loc='left')
    ax.legend(frameon=False, fontsize=8, loc='lower right')
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    ax.spines['left'].set_color('#c3c2b7')
    ax.spines['bottom'].set_color('#c3c2b7')
    ax.tick_params(colors=MUTED)
    ax.grid(axis='x', color=TRACK, lw=0.5)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig('slot_usage.png', dpi=300, bbox_inches='tight')
    plt.close('all')
    print('\nFigures saved: network_map.png, slot_usage.png')


#=============================================================================================================================
#  Run the program
#=============================================================================================================================
if __name__ == '__main__':
    hub, Airports, q = read_data("DemandGroup17.xlsx")
    Aircrafts = {k: Aircraft(k, AC_DATA[k]) for k in AC_DATA}

    d = {(i, j): distance(Airports[i], Airports[j]) for i in Airports for j in Airports if i != j}
    Y = {(i, j): 5.9 * d[i, j]**-0.76 + 0.043 for (i, j) in d}       # yield [EUR/RPK] (Appendix A)

    Routes = generate_routes(hub, Airports, Aircrafts, d)
    print_route_counts(Routes, Aircrafts)

    start_time = time()
    Network_Fleet_Problem(hub, Airports, Aircrafts, Routes, q, d, Y)
    print('Run Time =', time() - start_time)