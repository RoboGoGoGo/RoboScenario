"""Plan conservative base translations within native floor and fixture footprints."""

import heapq

import numpy as np


def planar_drive_command(world_velocity, slide_axes, frame_turn):
    """Invert the native planar slide geometry and its controller frame rotation."""
    vector, axes = np.asarray(world_velocity,dtype=float), np.asarray(slide_axes,dtype=float)
    if (vector.shape != (2,) or axes.shape != (2,2) or not np.isfinite(vector).all()
            or not np.isfinite(axes).all() or not np.isfinite(frame_turn) or abs(np.linalg.det(axes)) < .75):
        raise ValueError("Measured base slides must span a finite native XY frame")
    joint = np.linalg.solve(axes,vector)
    c,s = np.cos(frame_turn),np.sin(frame_turn)
    return np.asarray([[c,-s],[s,c]]) @ joint


def obstacle_rectangles(obstacles):
    value = np.asarray(obstacles,dtype=float)
    if not value.size:
        return np.empty((0,5))
    if value.ndim==2 and value.shape[1]==5:
        result = value
    elif value.ndim==3 and value.shape[1:]==(2,2):
        result = np.column_stack((value.mean(1),(value[:,1]-value[:,0])/2,np.zeros(len(value))))
    else:
        raise ValueError("Use native AABBs or planar oriented obstacle bounds")
    if not np.isfinite(result).all() or np.any(result[:,2:4]<0):
        raise ValueError("Obstacle bounds must be finite and nonnegative")
    return result


def footprint_overlap(dx,dy,c,s,half,ox,oy,oc,os):
    # Four separating axes for two planar oriented rectangles.
    across,long = abs(c*oc+s*os),abs(c*os-s*oc)
    return ((np.abs(c*dx+s*dy)<=half[0]+across*ox+long*oy)
            &(np.abs(-s*dx+c*dy)<=half[1]+long*ox+across*oy)
            &(np.abs(oc*dx+os*dy)<=ox+across*half[0]+long*half[1])
            &(np.abs(-os*dx+oc*dy)<=oy+long*half[0]+across*half[1]))


def screened_pose_transition(start, target, floors, obstacles, *, half, offset, margin=.04):
    """Check a turn-then-drive shortcut against real footprint bounds."""
    origin, finish = np.asarray(start,dtype=float), np.asarray(target,dtype=float)
    half = np.asarray(half,dtype=float)+margin
    offset = np.asarray(offset,dtype=float)
    floors = np.asarray(floors,dtype=float).reshape(-1,2,2)
    obstacles = obstacle_rectangles(obstacles)
    if origin.shape != (3,) or finish.shape != (3,) or half.shape != (2,) or offset.shape != (2,):
        raise ValueError("A footprint transition needs two SE(2) poses and planar extents")
    dx = finish[:2]-origin[:2]
    turn = np.arctan2(np.sin(finish[2]-origin[2]),np.cos(finish[2]-origin[2]))
    degrees = np.linspace(origin[2],origin[2]+turn,max(2,int(np.ceil(abs(turn)/.10))+1))
    ticks = np.linspace(0.,1.,max(2,int(np.ceil(np.linalg.norm(dx)/.045))+1))
    poses = [(origin[:2],yaw) for yaw in degrees] + [(origin[:2]+tick*dx,finish[2]) for tick in ticks[1:]]
    for point,yaw in poses:
        c,s = np.cos(yaw),np.sin(yaw)
        rotation = np.asarray([[c,-s],[s,c]])
        center = point+rotation@offset
        axis_bounds = abs(rotation)@half
        if not any(np.all(center-axis_bounds >= low) and np.all(center+axis_bounds <= high) for low,high in floors):
            return False
        if len(obstacles):
            x,y,ox,oy,angles = obstacles.T
            overlap = footprint_overlap(x-center[0],y-center[1],c,s,half,ox,oy,np.cos(angles),np.sin(angles))
            if overlap.any():
                return False
    return True


def fixture_footprints(model, data, *, clearance_height=0.60, preserve_yaw=False):
    """Read the low collision geometry from a native kitchen reset."""
    floors, obstacles = [], []
    for index in range(model.ngeom):
        geom = model.geom(index)
        if (not (model.geom_contype[index] or model.geom_conaffinity[index])
                or not geom.name or geom.name.startswith(("robot", "gripper", "mobilebase", "obj_"))):
            continue
        box = model.geom_aabb[index]
        orientation = data.geom_xmat[index].reshape(3, 3)
        center = data.geom_xpos[index] + orientation @ box[:3]
        half = np.abs(orientation) @ box[3:]
        low, high = center - half, center + half
        if geom.name.startswith("floor_"):
            if "backing" not in geom.name:
                floors.append([low[:2], high[:2]])
        elif high[2] > 0.03 and low[2] < clearance_height:
            if preserve_yaw and abs(orientation[2,2])>.99999:
                angle = np.arctan2(orientation[1,0],orientation[0,0])
                obstacles.append([*center[:2],*box[3:5],angle])
            elif preserve_yaw:
                obstacles.append([*center[:2],*half[:2],0.])
            else:
                obstacles.append([low[:2], high[:2]])
    return np.asarray(floors, dtype=float), np.asarray(obstacles, dtype=float)


def plan_route(start, destination, floors, obstacles, *, radius=0.22, spacing=0.075):
    """Return a collision-screened XY route, or no route under this simplified geometry."""
    start, destination = np.asarray(start, dtype=float), np.asarray(destination, dtype=float)
    floors = np.asarray(floors, dtype=float).reshape(-1, 2, 2)
    obstacles = np.asarray(obstacles, dtype=float).reshape(-1, 2, 2)
    if (start.shape != (2,) or destination.shape != (2,) or not len(floors)
            or not all(np.isfinite(x).all() for x in (start, destination, floors, obstacles))
            or not 0.1 <= radius <= 0.5 or not 0.03 <= spacing <= 0.18):
        raise ValueError("Use finite XY geometry and a bounded base footprint")
    origin = floors[:, 0].min(0)
    extent = floors[:, 1].max(0) - origin
    shape = tuple(np.floor(extent / spacing).astype(int) + 1)
    if np.prod(shape) > 75_000 or min(shape) < 2:
        raise ValueError("Native room is outside the supported floor-grid bounds")
    free = np.zeros(shape, dtype=bool)
    unit = [origin[axis] + spacing * np.arange(n) for axis, n in enumerate(shape)]
    x, y = np.meshgrid(*unit, indexing="ij", sparse=True)
    for low, high in floors:
        free |= ((x >= low[0] + radius) & (x <= high[0] - radius)
                 & (y >= low[1] + radius) & (y <= high[1] - radius))
    for low, high in obstacles:
        dx = np.maximum(np.maximum(low[0] - x, x - high[0]), 0.0)
        dy = np.maximum(np.maximum(low[1] - y, y - high[1]), 0.0)
        free &= dx * dx + dy * dy > radius * radius
    allowed = np.argwhere(free)
    if not len(allowed):
        return []

    def nearest(point):
        distance = np.linalg.norm(origin + spacing * allowed - point, axis=1)
        best = int(distance.argmin())
        return tuple(map(int, allowed[best])) if distance[best] <= 0.31 else None

    source, target = nearest(start), nearest(destination)
    if source is None or target is None:
        return []
    queue = [(0.0, 0.0, source)]
    precede = {source: None}
    cost = {source: 0.0}
    movements = [(i, j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j]
    while queue:
        _, distance, node = heapq.heappop(queue)
        if node == target:
            break
        if distance != cost[node]:
            continue
        a, b = node
        for i, j in movements:
            step = a + i, b + j
            z, w = step
            if not (0 <= z < shape[0] and 0 <= w < shape[1] and free[step]):
                continue
            if i and j and not (free[z, b] and free[a, w]):
                continue
            length = distance + (1.41421356237 if i and j else 1.0)
            if length >= cost.get(step, float("inf")):
                continue
            cost[step], precede[step] = length, node
            heuristic = float(np.hypot(z - target[0], w - target[1]))
            heapq.heappush(queue, (length + heuristic, length, step))
    if target not in precede:
        return []
    indexed = []
    node = target
    while node is not None:
        indexed.append(node)
        node = precede[node]
    indexed.reverse()
    compact = [indexed[0]]
    previous = None
    for a, b in zip(indexed[:-1], indexed[1:], strict=True):
        heading = b[0] - a[0], b[1] - a[1]
        if previous is not None and heading != previous:
            compact.append(a)
        previous = heading
    if compact[-1] != target:
        compact.append(target)
    return [origin + spacing * np.asarray(node, dtype=float) for node in compact]


def plan_base_poses(start, destination, floors, obstacles, *, half, offset, spacing=.11, headings=16, margin=.025):
    """Screen an offset, oriented base rectangle in native fixture XY geometry."""
    start, destination = np.asarray(start, dtype=float), np.asarray(destination, dtype=float)
    floors = np.asarray(floors, dtype=float).reshape(-1, 2, 2)
    obstacles = obstacle_rectangles(obstacles)
    half, offset = np.asarray(half, dtype=float), np.asarray(offset, dtype=float)
    if (start.shape != (3,) or destination.shape != (3,) or half.shape != (2,) or offset.shape != (2,)
            or not len(floors) or not all(np.isfinite(value).all() for value in (
                floors, obstacles, half, offset, start, destination,
            )) or not .06 <= spacing <= .18 or not 8 <= headings <= 32 or np.min(half) < .07
            or not 0 <= margin <= .08):
        raise ValueError("Expected bounded, finite native base footprint and SE(2) endpoints")
    half = half + margin
    origin = floors[:, 0].min(0)
    span = floors[:, 1].max(0) - origin
    shape = tuple(np.floor(span/spacing).astype(int)+1)
    if min(shape) < 2 or np.prod(shape)*headings > 400_000:
        raise ValueError("Room exceeds the bounded base pose lattice")
    coords = [origin[i] + spacing*np.arange(n) for i,n in enumerate(shape)]
    grid_x, grid_y = np.meshgrid(*coords, indexing="ij", sparse=True)
    angles = 2*np.pi*np.arange(headings)/headings
    ox,oy,ohx,ohy,orot = obstacles.T
    obstacle_columns = tuple(zip(ox,oy,ohx,ohy,np.cos(orot),np.sin(orot),strict=True))

    def open_at(yaw):
        c, s = np.cos(yaw), np.sin(yaw)
        cx = grid_x + c*offset[0]-s*offset[1]
        cy = grid_y + s*offset[0]+c*offset[1]
        ex, ey = abs(c)*half[0]+abs(s)*half[1], abs(s)*half[0]+abs(c)*half[1]
        open_ = np.zeros(shape, dtype=bool)
        for lo, hi in floors:
            open_ |= (cx >= lo[0]+ex) & (cx <= hi[0]-ex) & (cy >= lo[1]+ey) & (cy <= hi[1]-ey)
        for x,y,hx,hy,oc,os in obstacle_columns:
            open_ &= ~footprint_overlap(cx-x,cy-y,c,s,half,hx,hy,oc,os)
        return open_

    grid = np.stack([open_at(yaw) for yaw in angles], axis=-1)
    turning = np.stack([open_at(yaw+np.pi/headings) for yaw in angles], axis=-1)
    allowed = np.argwhere(grid)
    if not len(allowed):
        return []

    def nearest(pose):
        xy = origin + spacing*allowed[:, :2]
        dist = np.linalg.norm(xy-pose[:2], axis=1)
        yaw = np.abs(np.arctan2(np.sin(angles[allowed[:, 2]]-pose[2]), np.cos(angles[allowed[:, 2]]-pose[2])))
        score = np.where((dist <= .22) & (yaw <= 1.06*np.pi/headings), dist+.16*yaw, np.inf)
        idx = int(score.argmin())
        return tuple(map(int, allowed[idx])) if np.isfinite(score[idx]) else None

    source, target = nearest(start), nearest(destination)
    if source is None or target is None:
        return []
    motions = [(i, j, 0) for i in (-1,0,1) for j in (-1,0,1) if i or j] + [(0,0,i) for i in (-1,1)]
    frontier = [(0.,0.,source)]
    ways, costs = {source: None}, {source: 0.}
    while frontier:
        _, cost, node = heapq.heappop(frontier)
        if node == target:
            break
        if cost != costs[node]:
            continue
        x, y, rot = node
        for di, dj, dr in motions:
            a, b, yaw = x+di, y+dj, (rot+dr) % headings
            step = a,b,yaw
            if not (0 <= a < shape[0] and 0 <= b < shape[1] and grid[step]):
                continue
            if ((di and dj and not (grid[a,y,rot] and grid[x,b,rot]))
                    or (dr and not turning[x,y,rot if dr > 0 else yaw])):
                continue
            next_cost = cost + (1.15 if dr else 1.41421356237 if di and dj else 1.)
            if next_cost >= costs.get(step, float("inf")):
                continue
            costs[step], ways[step] = next_cost, node
            heuristic = float(np.hypot(target[0]-a, target[1]-b))
            heapq.heappush(frontier, (next_cost+heuristic,next_cost,step))
    if target not in ways:
        return []
    path = []
    node = target
    while node is not None:
        path.append(node)
        node = ways[node]
    path.reverse()
    compact = [path[0]]
    previous = None
    for a, b in zip(path[:-1], path[1:], strict=True):
        move = b[0]-a[0], b[1]-a[1], (b[2]-a[2]) % headings
        if previous is not None and (move != previous or move[2]):
            compact.append(a)
        previous = move
    if compact[-1] != target:
        compact.append(target)
    return [np.r_[origin+spacing*np.asarray(node[:2]), angles[node[2]]] for node in compact]
