import copy


class CanvasStateMixin:
    def save_state(self):
        state = {
            "wall_sets": copy.deepcopy(self.wall_sets),
            "walls": copy.deepcopy(self.walls),
            "current_wall": copy.deepcopy(self.current_wall) if self.current_wall else None,
            "drawing_wall": self.drawing_wall,
            "rooms": copy.deepcopy(self.rooms),
            "current_room_points": copy.deepcopy(self.current_room_points),
            "floor_openings": copy.deepcopy(getattr(self, "floor_openings", [])),
            "current_opening_points": copy.deepcopy(getattr(self, "current_opening_points", [])),
            "fixtures": copy.deepcopy(getattr(self, "fixtures", [])),
            "polylines": copy.deepcopy(self.polylines),
            "polyline_sets": copy.deepcopy(self.polyline_sets),
            "doors": copy.deepcopy(self.doors),
            "windows": copy.deepcopy(self.windows),
            "texts": copy.deepcopy(self.texts),
            "dimensions": copy.deepcopy(self.dimensions),
            "circles": copy.deepcopy(self.circles),
            "arcs": copy.deepcopy(self.arcs),
            "roofs": copy.deepcopy(getattr(self, "roofs", [])),
            "stairs": copy.deepcopy(getattr(self, "stairs", [])),
            "blueprints": copy.deepcopy(getattr(self, "blueprints", [])),
            "dimension_chains": copy.deepcopy(getattr(self, "dimension_chains", [])),
            "leader_callouts": copy.deepcopy(getattr(self, "leader_callouts", [])),
            "groups": copy.deepcopy(getattr(self, "groups", [])),
            "custom_assets": copy.deepcopy(getattr(self, "custom_assets", [])),
            "overrides_3d": copy.deepcopy(getattr(self, "overrides_3d", {})),
            "north_angle": float(getattr(self, "north_angle", 0.0)),
        }
        self.undo_stack.append(state)
        if getattr(self.config, "ENABLE_UNDO_REDO_LIMIT", True):
            limit = max(1, int(getattr(self.config, "UNDO_REDO_LIMIT", 50) or 50))
            while len(self.undo_stack) > limit:
                self.undo_stack.pop(0)
        import traceback
        stack = traceback.extract_stack()
        caller = stack[-2]
        print(f"save_state called from {caller.filename}:{caller.lineno} in {caller.name}")
        print(
            f"save_state: {len(self.wall_sets)} wall sets, {len(self.walls)} walls, "
            f"{len(self.rooms)} rooms, {len(getattr(self, 'roofs', []))} roofs"
        )

    def restore_state(self, state):
        self.wall_sets = copy.deepcopy(state["wall_sets"])
        self.walls = copy.deepcopy(state["walls"])
        self.current_wall = copy.deepcopy(
            state["current_wall"]) if state["current_wall"] else None
        self.drawing_wall = state["drawing_wall"]
        self.rooms = copy.deepcopy(state["rooms"])
        self.current_room_points = copy.deepcopy(state["current_room_points"])
        self.floor_openings = copy.deepcopy(state.get("floor_openings", []))
        self.current_opening_points = copy.deepcopy(state.get("current_opening_points", []))
        self.current_opening_preview = None
        self.fixtures = copy.deepcopy(state.get("fixtures", []))
        self.polylines = copy.deepcopy(state.get("polylines", []))
        self.polyline_sets = copy.deepcopy(state.get("polyline_sets", []))
        self.doors = copy.deepcopy(state.get("doors", []))
        self.windows = copy.deepcopy(state.get("windows", []))
        self.texts = copy.deepcopy(state.get("texts", []))
        self.dimensions = copy.deepcopy(state.get("dimensions", []))
        self.circles = copy.deepcopy(state.get("circles", []))
        self.arcs = copy.deepcopy(state.get("arcs", []))
        self.roofs = copy.deepcopy(state.get("roofs", []))
        self.stairs = copy.deepcopy(state.get("stairs", []))
        self.blueprints = copy.deepcopy(state.get("blueprints", []))
        self.dimension_chains = copy.deepcopy(state.get("dimension_chains", []))
        self.leader_callouts = copy.deepcopy(state.get("leader_callouts", []))
        self.groups = copy.deepcopy(state.get("groups", []))
        self.custom_assets = copy.deepcopy(state.get("custom_assets", []))
        self.overrides_3d = copy.deepcopy(state.get("overrides_3d", {}))
        self.north_angle = float(state.get("north_angle", 0.0))
        from ..geometry.room_holes import sync_stair_holes
        sync_stair_holes(self)
        self.snap_type = "none"
        self.queue_draw()
        if hasattr(self, "emit"):
            self.emit('content-changed')
        print(
            f"restore_state: {len(self.wall_sets)} wall sets, {len(self.walls)} walls, {len(self.rooms)} rooms")

    def undo(self):
        # We need at least 2 states: current state (to save) and previous state
        # (to restore)
        if len(self.undo_stack) < 2:
            print("Nothing to undo.")
            return

        # 1. Pop the current state (which represents the canvas NOW)
        current_state = self.undo_stack.pop()

        # 2. Move it to the redo stack so we can go back
        self.redo_stack.append(current_state)

        # 3. Peek at the *new* top of the undo stack (the PREVIOUS state)
        previous_state = self.undo_stack[-1]

        # 4. Restore that previous state
        self.restore_state(previous_state)

    def redo(self):
        if not self.redo_stack:
            print("Nothing to redo.")
            return

        # 1. Pop the next state from the redo stack
        next_state = self.redo_stack.pop()

        # 2. Push it back onto the undo stack (it becomes the current state)
        self.undo_stack.append(next_state)

        # 3. Restore it
        self.restore_state(next_state)
