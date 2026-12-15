"""The flow grid a launch-parameter group lays its cells out in."""

from qtflex import FlowGrid


class _FlowCells(FlowGrid):
    """A launch-parameter group: cells wrap from three columns down to one as the panel narrows."""

    def addLayout(self, layout, *_position):  # the old grid's call shape; the flow decides row and column
        return self.add_layout(layout)
