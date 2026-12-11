"""
Assignment Part 1 - Question 1B
Passenger Mix Flow problem (keypath formulation of Lecture 4, solved with column generation)
Southern Star
Hub = Madrid
"""


# Imports
from gurobipy import *
from openpyxl import load_workbook
from time import time

#  Settings
FILE = 'Group_17.xlsx'     # group data file with the sheets 'Flights' and 'Itineraries'
FICT = 'spill'             # name of the fictitious itinerary: passengers moved to it are lost (fare 0, uses no flight)
EPS  = 1e-6                # a column is only added if its reduced cost is below -EPS


#  Helper functions
def to_minutes(clock):
    """Convert a time like '07:10:00' to minutes after midnight (430)."""
    
    parts = str(clock).split(':')                      # ['07', '10', '00']
    
    return int(parts[0]) * 60 + int(parts[1])


def fare(itins, p):
    """Fare of itinerary p. The fictitious itinerary has a fare of 0 (lost passengers pay nothing)."""
    
    return 0 if p == FICT else itins[p]['fare']


def uses(itins, p, i):
    """delta_i^p of the lecture: 1 if flight i is part of itinerary p, 0 otherwise. The fictitious itinerary uses no flight."""
    
    return 0 if p == FICT else int(i in itins[p]['legs'])


#  Read the data
def read_data(file):
    """Read the flight schedule (sheet 1) and the passenger itineraries (sheet 2)."""
    wb = load_workbook(file, data_only=True)

    # Sheet 1: flights
    # flights[number] = origin, destination, departure and arrival time [min after midnight] and seat capacity
    # The column 'Ready' is used as the arrival time of the flight (the assignment calls it the arrival time).
    flights = {}
    
    for row in wb['Flights'].iter_rows(min_row=2, values_only=True):          # min_row=2 skips the header
        if row[0] is None:                                                    # skip empty rows at the end of the sheet
            continue
    
        number, origin, destination, departure, ready, capacity = row[:6]
        dep = to_minutes(departure)
        arr = to_minutes(ready)
    
        if arr <= dep:                                                        # the flight lands after midnight:
            arr += 24 * 60                                                    # add one day so that arr > dep
    
        flights[number] = {'origin': origin, 'destination': destination, 'dep': dep, 'arr': arr, 'cap': capacity}

    # Sheet 2: itineraries    
    # # itins[p] = origin, destination, list of flights used (1 or 2), fare, demand, departure, arrival and travel time
    itins = {}

    for row in wb['Itineraries'].iter_rows(min_row=2, values_only=True):
        if row[0] is None:
            continue

        p, origin, destination, flight1, flight2, price, demand = row[:7]
        legs = [flight1] if flight2 is None else [flight1, flight2]           # direct itinerary or connection at the hub
        dep  = flights[legs[0]]['dep']                                        # departure of the FIRST flight
        arr  = flights[legs[-1]]['arr']                                       # arrival of the LAST flight
        itins[p] = {'origin': origin, 'destination': destination, 'legs': legs, 'fare': price, 'demand': demand,
                    'dep': dep, 'arr': arr, 'time': arr - dep}                # 'time' = total travel time incl. connection
    return flights, itins


#  Recapture rates
def recapture_rates(itins):
    """Recapture rate b[p,r]: share of the passengers removed from itinerary p that accept the alternative itinerary r.
    Passengers can only move to an itinerary with the SAME origin and destination.
    - 10% of the passengers always refuse to be rescheduled
    - an extra 10% refuses if the departure time moves by 1 to 3 hours
    - an extra 20% refuses if the departure time moves by more than 3 hours
    - an extra 30% refuses if the total travel time increases by more than 2 hours
    Only feasible pairs get an entry in b. A pair that is not in b can never become a column of the model.
    """

    b = {}

    for p in itins:
        for r in itins:

            if p == r:
                continue                                                      # staying on p is not a recapture

            if itins[p]['origin'] != itins[r]['origin'] or itins[p]['destination'] != itins[r]['destination']:
                continue                                                      # different market: recapture impossible

            shift    = abs(itins[r]['dep'] - itins[p]['dep'])                 # change of departure time [min], earlier or later
            increase = itins[r]['time'] - itins[p]['time']                    # increase of total travel time [min]

            refuse = 0.10                                                     # always 10% refuses

            if 60 <= shift <= 180:                                            # departure moves by 1 to 3 hours
                refuse += 0.10

            if shift > 180:                                                   # departure moves by more than 3 hours
                refuse += 0.20

            if increase > 120:                                                # trip becomes more than 2 hours longer
                refuse += 0.30

            b[p, r] = round(1 - refuse, 2)                                    

    for p in itins:
        b[p, FICT] = 1.0                                                      # every passenger can always be spilled

    return b


#  Restricted Master Problem (keypath formulation)
def solve_RMP(flights, itins, b, columns, integer=False):
    """Build and solve the RMP with the given list of columns.
    A column is a pair (p, r): t[p,r] = number of passengers that want itinerary p and are moved to itinerary r.
    r = FICT means that the passengers are spilled and lost.
    integer=False -> LP relaxation (needed to get dual variables); integer=True -> t must be a whole number of passengers.
    """

    model = Model('RMP')
    model.setParam('OutputFlag', 0)                    # no Gurobi log on the screen for every iteration
    model.setParam('Method', 1)                        # dual simplex: gives a basic solution and the same duals on every run
    model.setParam('MIPGap', 0)                        # only used for the integer RMP: solve it to proven optimality
    model.setParam('Threads', 1)                       # one thread: the same solution path on every computer

    # Decision variables
    t = {}

    for (p, r) in columns:
        t[p, r] = model.addVar(lb=0, vtype=GRB.INTEGER if integer else GRB.CONTINUOUS, name=f't({p},{r})')

    model.update()

    # Objective: minimise the revenue that is lost by moving passengers away from their keypath
    # moving one passenger from p to r loses fare_p and wins back b[p,r]*fare_r (only a share b accepts the alternative)
    model.setObjective(quicksum((fare(itins, p) - b[p, r] * fare(itins, r)) * t[p, r] for (p, r) in columns), GRB.MINIMIZE)

    # Constraint 1: capacity of every flight
    # Q_i = unconstrained demand of flight i = all passengers that would like to be on flight i
    # (passengers removed from flight i) - (passengers recaptured on flight i) >= Q_i - CAP_i
    cap_con = {}

    for i in flights:
        Q_i        = sum(itins[p]['demand'] for p in itins if i in itins[p]['legs'])
        removed    = quicksum(uses(itins, p, i) * t[p, r] for (p, r) in columns)                # p uses flight i
        recaptured = quicksum(uses(itins, r, i) * b[p, r] * t[p, r] for (p, r) in columns)      # r uses flight i
        cap_con[i] = model.addConstr(removed - recaptured >= Q_i - flights[i]['cap'], name=f'Capacity({i})')

    # Constraint 2: not more passengers can be removed from an itinerary than its demand
    dem_con = {}
    for p in itins:
        dem_con[p] = model.addConstr(quicksum(t[q, r] for (q, r) in columns if q == p) <= itins[p]['demand'],
                                     name=f'Demand({p})')

    model.optimize()

    if model.status != GRB.OPTIMAL:
        print('RMP was not solved to optimality, Gurobi status', model.status)
        exit(0)

    return model, t, cap_con, dem_con


#  Pricing problem
def reduced_cost(p, r, itins, b, pi, sigma):
    """Reduced cost of the column t[p,r] for the current dual variables.

    c'[p,r] = (fare_p - sum of pi over the flights of p) - b[p,r] * (fare_r - sum of pi over the flights of r) - sigma_p
    pi[i]    >= 0 : value of one extra seat on flight i          (dual of the capacity constraint)
    sigma[p] <= 0 : value of one extra passenger of itinerary p  (dual of the demand constraint)

    A negative reduced cost means: moving passengers from p to r lowers the lost revenue -> the column must be added.
    """

    modified_fare_p = itins[p]['fare'] - sum(pi[i] for i in itins[p]['legs'])
    modified_fare_r = itins[r]['fare'] - sum(pi[j] for j in itins[r]['legs'])

    return modified_fare_p - b[p, r] * modified_fare_r - sigma[p]


#  Column generation loop and final integer RMP
def column_generation(flights, itins, b, show=True, max_new=None):
    """Solve the Passenger Mix Flow problem with column generation. Returns a dictionary with all results.
    max_new = maximum number of columns added per iteration. None (default) adds ALL columns with a negative reduced
    cost, which is what we use for the results in the report. A number is only used in the analysis script.
    """
    start = time()

    # Start: the initial RMP has only the spill option for every itinerary
    # With these columns the RMP is always feasible: any shortage of seats can be solved by spilling passengers.
    columns   = [(p, FICT) for p in itins]
    n_initial = len(columns)

    # Columns that can be generated: recapture between itineraries of the same market
    candidates = [(p, r) for (p, r) in b if r != FICT]

    history   = []                                     # per iteration: (iteration, columns in RMP, objective, columns added)
    iteration = 0

    while True:
        iteration += 1

        # Solve the relaxed RMP with the current columns
        model, t, cap_con, dem_con = solve_RMP(flights, itins, b, columns, integer=False)

        #     and get the dual variables of the two sets of constraints
        pi    = {i: cap_con[i].Pi for i in flights}    # one per flight
        sigma = {p: dem_con[p].Pi for p in itins}      # one per itinerary

        # Pricing problem: reduced cost of every recapture column that is not in the RMP yet
        priced = []
        for (p, r) in candidates:
            if (p, r) not in columns:
                rc = reduced_cost(p, r, itins, b, pi, sigma)

                if rc < -EPS:                          # this column "prices out": it would lower the lost revenue
                    priced.append((rc, p, r))

        priced.sort()                                  # most negative reduced cost first
        new_columns = [(p, r) for (rc, p, r) in priced[:max_new]]      # max_new=None keeps all of them

        history.append((iteration, len(columns), model.ObjVal, len(new_columns)))
        if show:
            print(f'Iteration {iteration}: {len(columns):3d} columns, lost revenue = {model.ObjVal:12.2f}, '
                  f'{len(new_columns):3d} columns with negative reduced cost are added')

        # New column? if no column prices out, the LP solution cannot be improved by any column outside the RMP: stop
        if len(new_columns) == 0:
            break

        # Update the RMP: add the new columns and go back to
        columns += new_columns

    lp_objective = model.ObjVal                        # optimal value of the last relaxed RMP (= LP bound)

    # Solve the integer RMP: same columns, but now with integer variables
    # The variables were only relaxed to obtain dual variables. Passengers are whole persons, so the final answer
    # must be an integer. No new columns are generated in this step.
    int_model, int_t, int_cap, int_dem = solve_RMP(flights, itins, b, columns, integer=True)

    return {'columns': columns, 'n_initial': n_initial, 'iterations': iteration, 'history': history,
            'lp_objective': lp_objective, 'pi': pi, 'sigma': sigma,
            'objective': int_model.ObjVal, 't': {c: int_t[c].X for c in columns}, 'runtime': time() - start}


#  KPIs and printing of the results (Task 3)
def passenger_numbers(itins, b, t):
    """Count the passengers of a solution t[p,r]."""

    removed    = sum(t.values())                                             # taken off their preferred itinerary
    to_fict    = sum(t[p, r] for (p, r) in t if r == FICT)                   # moved to the fictitious itinerary
    offered    = removed - to_fict                                           # offered another real itinerary
    recaptured = sum(b[p, r] * t[p, r] for (p, r) in t if r != FICT)         # accepted that other itinerary
    demand     = sum(itins[p]['demand'] for p in itins)

    return {'demand': demand, 'removed': removed, 'to_fict': to_fict, 'offered': offered, 'recaptured': recaptured,
            'lost': removed - recaptured,                                    # fictitious itinerary + refused the alternative
            'carried': demand - removed + recaptured}


def flight_load(flights, itins, b, t, i):
    """Number of passengers on flight i in the solution t: keypath passengers that stay + recaptured passengers."""

    load = sum(itins[p]['demand'] for p in itins if i in itins[p]['legs'])   # everybody on their keypath

    for (p, r) in t:
        load -= uses(itins, p, i) * t[p, r]                                  # passengers removed from flight i
        load += uses(itins, r, i) * b[p, r] * t[p, r]                        # passengers recaptured on flight i

    return load


def print_results(flights, itins, b, res):

    t       = res['t']
    pax     = passenger_numbers(itins, b, t)
    revenue = sum(itins[p]['fare'] * itins[p]['demand'] for p in itins)      # revenue if every passenger could fly
    line    = '=' * 100

    print('\n' + line + '\nPassenger Mix Flow - results of the final (integer) RMP\n' + line)
    print(f"Objective value (lost revenue)       : {res['objective']:12.2f} EUR")
    print(f"  LP relaxation of the final RMP     : {res['lp_objective']:12.2f} EUR"
          f"   (integrality gap {100 * (res['objective'] - res['lp_objective']) / res['lp_objective']:.4f}%)")
    print(f"Unconstrained revenue                : {revenue:12.2f} EUR")
    print(f"Revenue of the passenger mix         : {revenue - res['objective']:12.2f} EUR")

    print(f"\nTotal demand                         : {pax['demand']:10.1f} passengers")
    print(f"Spilled (removed from their keypath) : {pax['removed']:10.1f}")
    print(f"  moved to the fictitious itinerary  : {pax['to_fict']:10.1f}")
    print(f"  offered another itinerary          : {pax['offered']:10.1f}")
    print(f"     of which recaptured             : {pax['recaptured']:10.1f}")
    print(f"     of which refused                : {pax['offered'] - pax['recaptured']:10.1f}")
    print(f"Passengers not transported           : {pax['lost']:10.1f}")
    print(f"Passengers carried                   : {pax['carried']:10.1f}")

    seats = sum(flights[i]['cap'] for i in flights)
    load  = sum(flight_load(flights, itins, b, t, i) for i in flights)
    full  = sum(1 for i in flights if flight_load(flights, itins, b, t, i) > flights[i]['cap'] - 1)
  
    print(f"Average flight load factor           : {100 * load / seats:10.1f} %")
    print(f"Flights with less than 1 free seat   : {full:10d} of {len(flights)}")

    print(f"\nColumns in the RMP before column generation : {res['n_initial']}")
    print(f"Columns in the RMP after column generation  : {len(res['columns'])}")
    print(f"Iterations (RMP solves) to converge         : {res['iterations']}")
    print(f"Runtime                                     : {res['runtime']:.2f} s")

    # Decision variables of the first 5 itineraries
    print('\nNon-zero decision variables t[p,r] of the first 5 itineraries (final integer RMP):')
    for p in list(itins)[:5]:
        it = itins[p]
        print(f"  Itinerary {p}: {it['origin']}-{it['destination']} on {'+'.join(it['legs'])}, "
              f"fare {it['fare']}, demand {it['demand']}")
  
        moved = 0
  
        for (q, r) in res['columns']:
            if q == p and t[q, r] > EPS:
                moved += t[q, r]
  
                if r == FICT:
                    print(f"      t[{p},{FICT}] = {t[q, r]:5.0f}   spilled and lost")
  
                else:
                    print(f"      t[{p},{r}] = {t[q, r]:5.0f}   b = {b[q, r]:.1f} -> "
                          f"{b[q, r] * t[q, r]:.1f} passengers recaptured on itinerary {r} (fare {itins[r]['fare']})")
  
        received = sum(b[q, r] * t[q, r] for (q, r) in t if r == p)
        print(f"      stay on itinerary {p}: {it['demand'] - moved:.0f}, recaptured from other itineraries: {received:.1f}")

    # Dual variables of the first 5 flights
    print('\nDual variables of the first 5 flights (last relaxed RMP) and their load in the final solution:')
    print('  Flight   Route      Capacity  Unconstrained demand   Load   pi [EUR/seat]')
  
    for i in list(flights)[:5]:
        Q_i = sum(itins[p]['demand'] for p in itins if i in itins[p]['legs'])
        print(f"  {i}   {flights[i]['origin']}-{flights[i]['destination']}  {flights[i]['cap']:8d}  {Q_i:20d}  "
              f"{flight_load(flights, itins, b, t, i):6.1f}  {res['pi'][i]:10.2f}")

    # Dual variables of the first 5 itineraries (not asked, but useful for the discussion)
    print('\nDual variables sigma of the first 5 itineraries (last relaxed RMP):')

    for p in list(itins)[:5]:
        print(f"  sigma[{p}] = {res['sigma'][p] + 0:8.2f}")                    # + 0 turns -0.0 into 0.0


#  Main
if __name__ == '__main__':
    flights, itins = read_data(FILE)
    b              = recapture_rates(itins)

    print(f'{len(flights)} flights, {len(itins)} itineraries, '
          f'{len([c for c in b if c[1] != FICT])} feasible recapture pairs (same origin and destination)\n')

    results = column_generation(flights, itins, b)
    print_results(flights, itins, b, results)
