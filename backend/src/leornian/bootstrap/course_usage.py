from leornian.agent_runtime.usage_view import CallReceipts, ToolBoundaries
from leornian.modules.tutor.deliveries import Deliveries


class CourseUsage:
    def __init__(self, connection):
        self.receipts = CallReceipts(connection)
        self.deliveries = Deliveries(connection)

    def with_outcomes(self, actor, calls):
        if not calls:
            return calls
        ids = [call.call_id for call in calls]
        reviews = self.deliveries.review_verdicts(actor, ids)
        boundaries = self.receipts.tool_boundaries(actor, ids)
        return [call.model_copy(update={
            "review_verdict": reviews.get(call.call_id),
            "tool_boundaries": ToolBoundaries(**boundaries.get(call.call_id, {})),
        }) for call in calls]

    def list(self, actor, conversation_id):
        return self.with_outcomes(actor, self.receipts.list(actor, conversation_id))

    def calls(self, actor, conversation_id, before=None):
        return self.with_outcomes(actor, self.receipts.calls(actor, conversation_id, before))

    def get(self, actor, call_id):
        return self.with_outcomes(actor, [self.receipts.get(actor, call_id)])[0]
