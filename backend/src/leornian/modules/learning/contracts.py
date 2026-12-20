from datetime import datetime
from typing import Annotated, Literal, Protocol, Self
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from leornian.modules.execution.contracts import CourseEnvironment, EnvironmentRequirement, RecipeId
from leornian.modules.identity.contracts import Actor
from leornian.modules.knowledge.contracts import Material, SourceRef
from leornian.modules.learning.competencies import DEFINITIONS
from leornian.modules.learning.competencies import (
    CompetencyDefinition as CompetencyDefinition,
)
from leornian.modules.learning.competencies import (
    TeachingFramework as TeachingFramework,
)
from leornian.modules.learning.competencies import (
    competency_catalog as competency_catalog,
)
from leornian.modules.learning.material_contracts import MaterialCitation, citation_key
from leornian.modules.learning.material_contracts import (
    material_content_key as material_content_key,
)
from leornian.modules.learning.review_contracts import (
    ActivityResponse as ActivityResponse,
)
from leornian.modules.learning.review_contracts import (
    PresentReview as PresentReview,
)
from leornian.modules.learning.review_contracts import (
    ReviewActivity as ReviewActivity,
)
from leornian.modules.learning.review_contracts import (
    ReviewLog as ReviewLog,
)
from leornian.shared_kernel.contracts import Contract


class GoalMaterialScope(Contract):
    contract: Literal["goal-material-scope.v1"] = "goal-material-scope.v1"
    language: str | None = Field(default=None, min_length=1, max_length=80)
    language_version: str | None = Field(default=None, min_length=1, max_length=80)
    framework: str | None = Field(default=None, min_length=1, max_length=100)
    framework_version: str | None = Field(default=None, min_length=1, max_length=80)
    authorized_official_sources: bool = Field(strict=True)
    authorized_public_sources: bool = Field(
        default=False, strict=True, exclude_if=lambda value: not value,
    )

    @field_validator("language", "language_version", "framework", "framework_version")
    @classmethod
    def explicit_subject(cls, value):
        if value is not None and not value.strip():
            raise ValueError("Course subject labels cannot be blank")
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def confirmed(self) -> Self:
        if not self.authorized_official_sources:
            raise ValueError("Official-source discovery requires explicit authorization")
        if self.language_version and not self.language:
            raise ValueError("A language version requires its language")
        if self.framework and not self.language:
            raise ValueError("A framework requires its language")
        if self.framework_version and not self.framework:
            raise ValueError("A framework version requires its framework")
        return self


class GoalInput(Contract):
    title: str = Field(min_length=3, max_length=120)
    motivation: str = Field(default="", max_length=1200)
    material_scope: GoalMaterialScope | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )

    @field_validator("title", "motivation", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class GoalRename(Contract):
    title: str = Field(min_length=1, max_length=120)
    motivation: str | None = Field(default=None, max_length=1200)

    @field_validator("title", mode="before")
    @classmethod
    def trim_title(cls, value):
        return value.strip() if isinstance(value, str) else value


class GoalRequest(Contract):
    id: UUID
    actor_id: UUID
    title: str
    motivation: str
    material_scope: GoalMaterialScope | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


class Goal(Contract):
    id: UUID
    title: str
    motivation: str
    created_at: datetime
    material_scope: GoalMaterialScope | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


class LearningFacade(Protocol):
    def request_goal(self, actor: Actor, key: str, data: GoalInput) -> GoalRequest: ...
    def create_goal(self, actor: Actor, request_id: UUID) -> Goal: ...
    def list_goals(self, actor: Actor) -> list[Goal]: ...
    def get_goal(self, actor: Actor, goal_id: UUID) -> Goal: ...


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
NodeKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]


class CurriculumTechnology(Contract):
    name: ShortText
    version: ShortText | None = None


class CurriculumText(Contract):
    key: NodeKey
    title: ShortText
    role: Literal["primary", "reference"]
    source_url: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)
    ] | None = None
    edition: ShortText | None = None
    material_citations: list[MaterialCitation] = Field(min_length=1)


class CurriculumChapter(Contract):
    text_key: NodeKey
    title: ShortText
    source_url: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)
    ] | None = None
    document_id: UUID | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def source_locator(self) -> Self:
        if self.source_url is None and self.document_id is None:
            raise ValueError("A chapter needs its observed URL or exact supplied document")
        return self


class CurriculumProject(Contract):
    title: ShortText
    outcome: str = Field(min_length=1, max_length=1200)
    conventions: list[ShortText] = Field(default_factory=list)


class PlannedReading(Contract):
    title: ShortText
    source_url: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)
    ] | None = None
    document_id: UUID | None = None
    document_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def located(self) -> Self:
        if self.source_url is None and self.document_id is None:
            raise ValueError("A planned reading needs an observed URL or supplied document")
        if (self.document_id is None) != (self.document_revision is None):
            raise ValueError("A planned document needs its exact revision")
        return self


class NodeMaterialPlan(Contract):
    stage_key: NodeKey | None = Field(default=None, exclude_if=lambda value: value is None)
    topics: list[ShortText] = Field(default_factory=list, max_length=12)
    technologies: list[ShortText] = Field(default_factory=list, max_length=16)
    readings: list[PlannedReading] = Field(default_factory=list, max_length=12)


LearningMode = Literal["exploration", "systematic", "capability", "exam"]
Verification = Literal["concept", "execution", "transfer", "outcome"]
Responsibility = Literal["independent", "supervise", "delegate", "collaborate"]


class LocalTeachingFramework(Contract):
    name: ShortText
    method: ShortText
    criteria: ShortText
    basis: Literal["learner_goal", "planning_evidence"]


class LearningDesign(Contract):
    outcome: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
    framework: TeachingFramework
    mode: LearningMode
    local_framework: LocalTeachingFramework | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    supporting_frameworks: list[TeachingFramework] = Field(
        default_factory=list, exclude_if=lambda value: not value,
    )

    @model_validator(mode="after")
    def distinct_frameworks(self) -> Self:
        frameworks = [self.framework, *self.supporting_frameworks]
        if len(set(frameworks)) != len(frameworks):
            raise ValueError("Choose distinct primary and supporting frameworks")
        return self


class EvidenceTask(Contract):
    scenario: ShortText
    criteria: ShortText
    learner: ShortText
    ai: ShortText | None = Field(default=None, exclude_if=lambda value: value is None)
    transfer: ShortText | None = Field(default=None, exclude_if=lambda value: value is None)
    verification: Verification | None = Field(default=None, exclude_if=lambda value: value is None)


class NodeCompetency(Contract):
    name: ShortText
    depth: int = Field(strict=True, ge=1, le=4)
    priority: Literal["core", "support", "optional"]
    evidence: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    responsibility: Responsibility
    task: EvidenceTask | None = Field(default=None, exclude_if=lambda value: value is None)
    definition_id: str | None = Field(
        default=None, pattern=r"^[a-z]+\.[a-z][a-z0-9_-]{0,63}$", exclude_if=lambda v: v is None,
    )
    definition_version: str | None = Field(
        default=None, pattern=r"^[1-9][0-9]{0,7}$", exclude_if=lambda v: v is None,
    )

    @model_validator(mode="after")
    def known_definition(self) -> Self:
        if self.task and self.responsibility != "independent" and not self.task.ai:
            raise ValueError("Specify the AI contribution for a shared task")
        if self.task and self.task.verification:
            if self.responsibility == "independent" and self.task.verification == "outcome":
                raise ValueError("An outcome review cannot certify an independent decision")
            if self.task.verification == "transfer" and not self.task.transfer:
                raise ValueError("State the new situation for a transfer check")
        if self.definition_id is None and self.definition_version is None:
            return self
        if not self.definition_id or not self.definition_version:
            raise ValueError("Give both definition_id and definition_version")
        if not self.definition_id.startswith("local.") and (
            self.definition_id, self.definition_version
        ) not in DEFINITIONS:
            raise ValueError("Choose a published competency version or a course-local definition")
        return self


class NodeLearningDesign(Contract):
    framework: TeachingFramework | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    competencies: list[NodeCompetency] = Field(
        default_factory=list, exclude_if=lambda value: not value,
    )

    @model_validator(mode="after")
    def distinct_competencies(self) -> Self:
        if len({item.name.casefold() for item in self.competencies}) != len(self.competencies):
            raise ValueError("Describe each competency once per node")
        return self


class RouteCurriculum(Contract):
    contract: Literal["route-curriculum.v1", "route-curriculum.v2"] = "route-curriculum.v1"
    basis: Literal["selected_materials", "model_knowledge"] = Field(
        default="selected_materials", exclude_if=lambda value: value == "selected_materials",
    )
    technologies: list[CurriculumTechnology] = Field(default_factory=list)
    texts: list[CurriculumText]
    project: CurriculumProject | None = Field(default=None, exclude_if=lambda value: value is None)
    learning_design: LearningDesign | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )

    @model_validator(mode="before")
    @classmethod
    def infer_contract(cls, value):
        if isinstance(value, dict):
            if "contract" not in value and value.get("learning_design"):
                return {**value, "contract": "route-curriculum.v2"}
            if value.get("contract", "route-curriculum.v1") == "route-curriculum.v1":
                if not value.get("technologies") or not value.get("project"):
                    raise ValueError("A v1 curriculum needs technologies and a project")
        return value

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if (self.contract == "route-curriculum.v2") != bool(self.learning_design):
            raise ValueError("Use learning_design with route-curriculum.v2")
        if (self.learning_design and self.learning_design.framework == "engineering"
                and not self.project):
            raise ValueError(
                "An engineering route needs a continuing project. "
                "Use concept for standalone code examples without a project."
            )
        if len({text.key for text in self.texts}) != len(self.texts):
            raise ValueError("Selected curriculum texts need unique keys")
        if self.basis == "selected_materials" and not any(
            text.role == "primary" for text in self.texts
        ):
            raise ValueError("A curriculum needs a primary textbook or guide")
        if len({item.name.casefold() for item in self.technologies}) != len(self.technologies):
            raise ValueError("Choose one version for each curriculum technology")
        if any(
            citation.purpose != "planning"
            for text in self.texts for citation in text.material_citations
        ):
            raise ValueError("Curriculum selection needs planning-purpose evidence")
        return self


class PlanNode(NodeLearningDesign):
    key: NodeKey
    title: ShortText
    objective: str = Field(min_length=1, max_length=600)
    estimated_minutes: int = Field(ge=5, le=240, strict=True)
    prerequisite_keys: list[NodeKey] = []
    source_refs: list[SourceRef] = []
    material_citations: list[MaterialCitation] = Field(default_factory=list)
    curriculum_chapters: list[CurriculumChapter] = Field(
        default_factory=list, exclude_if=lambda value: not value,
    )
    project_milestone: ShortText | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    material_plan: NodeMaterialPlan | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


class PlanDocument(Contract):
    title: ShortText
    summary: str = Field(min_length=1, max_length=1200)
    assumptions: list[ShortText] = Field(max_length=4)
    nodes: list[PlanNode] = Field(min_length=1)
    environment_recipes: list[RecipeId] = Field(
        default_factory=list, max_length=16, exclude_if=lambda value: not value,
    )
    environment_dependencies: list[CourseEnvironment] = Field(
        default_factory=list, max_length=16, exclude_if=lambda value: not value,
    )
    environment_gaps: list[ShortText] = Field(
        default_factory=list, max_length=16, exclude_if=lambda value: not value,
    )
    curriculum: RouteCurriculum | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )

    @model_validator(mode="after")
    def ordered_dependencies(self) -> Self:
        previous = set()
        design = self.curriculum.learning_design if self.curriculum else None
        for node in self.nodes:
            if node.key in previous or not set(node.prerequisite_keys) <= previous:
                raise ValueError("Node keys must be unique; prerequisites must precede the node")
            if len(set(node.prerequisite_keys)) != len(node.prerequisite_keys):
                raise ValueError("Repeated prerequisites are not allowed")
            if not node.objective.strip():
                raise ValueError("A node needs a concrete learning objective")
            if design:
                if not node.competencies:
                    raise ValueError(f"Node {node.key} needs competencies and observable evidence")
                if node.framework and node.framework not in (
                    design.framework, *design.supporting_frameworks,
                ):
                    raise ValueError(f"Node {node.key} must use a declared teaching framework")
                for skill in node.competencies:
                    definition = DEFINITIONS.get((skill.definition_id, skill.definition_version))
                    if definition and definition.framework not in (
                        design.framework, *design.supporting_frameworks,
                    ):
                        raise ValueError(
                            f"Node {node.key}: declare the {definition.framework} framework "
                            f"for {definition.id}"
                        )
                if node.project_milestone and not self.curriculum.project:
                    raise ValueError("Project milestones require a project")
            elif node.competencies or node.framework:
                raise ValueError("Node competencies and frameworks require a learning_design")
            refs = [(ref.source_id, ref.revision) for ref in node.source_refs]
            if len(set(refs)) != len(refs):
                raise ValueError("Repeated source references are not allowed")
            citations = [citation_key(c) for c in node.material_citations]
            if len(set(citations)) != len(citations):
                raise ValueError("Repeated material citations are not allowed")
            if self.curriculum:
                if (
                    self.curriculum.basis == "selected_materials"
                    and not node.curriculum_chapters
                ):
                    raise ValueError("Every curriculum node needs selected chapters")
                if node.curriculum_chapters and not node.material_citations:
                    raise ValueError(
                        "A curriculum node needs its selected text's planning citation"
                    )
                if any(chapter.text_key not in {text.key for text in self.curriculum.texts}
                       for chapter in node.curriculum_chapters):
                    raise ValueError("Node chapters must belong to the selected curriculum")
            elif node.curriculum_chapters or node.project_milestone:
                raise ValueError("Node curriculum details need the route curriculum")
            if node.material_plan and node.material_plan.technologies:
                names = {item.name for item in self.curriculum.technologies} if (
                    self.curriculum
                ) else set()
                if not set(node.material_plan.technologies) <= names:
                    raise ValueError(
                        "Node material technologies must belong to the route curriculum"
                    )
            previous.add(node.key)
        if design:
            if local := design.local_framework:
                local_nodes = [
                    node for node in self.nodes
                    if any((skill.definition_id or "").startswith("local.")
                           for skill in node.competencies)
                ]
                if not local_nodes:
                    raise ValueError("Bind the course-local framework to local.* competencies")
                if local.basis == "planning_evidence" and any(
                    not node.source_refs and not node.material_citations for node in local_nodes
                ):
                    raise ValueError("Each local framework node needs its exact planning evidence")
            if not any(
                item.priority == "core" for node in self.nodes for item in node.competencies
            ):
                raise ValueError("The route needs a core competency for its outcome")
            if (self.environment_recipes or self.environment_dependencies) and (
                not self.curriculum.technologies
            ):
                raise ValueError(
                    "Executable course environments need curriculum technologies. "
                    'Declare curriculum.technologies as objects, e.g. [{"name":"Python"}]. '
                    "For stable examples omit material_plan. For required readings use only "
                    'the corresponding names in material_plan.technologies, e.g. ["Python"].'
                )
        if not self.summary.strip():
            raise ValueError("Plan summary cannot be empty")
        if len(set(self.environment_recipes)) != len(self.environment_recipes):
            raise ValueError("Route environment recipes must be unique")
        scopes = [(item.language, item.build) for item in self.environment_dependencies]
        if len(set(scopes)) != len(scopes):
            raise ValueError("Combine course dependencies for the same language and build mode.")
        return self


class PlanRevision(Contract):
    id: UUID
    revision: int
    predecessor_revision: int
    document: PlanDocument
    sources: list[Material]
    created_at: datetime


class LearningPlan(Contract):
    id: UUID
    goal_id: UUID
    latest: PlanRevision
    active: PlanRevision | None


class PlanConfirmation(Contract):
    plan_id: UUID
    revision: int
    confirmed_at: datetime


class ConfirmDynamicPlan(Contract):
    expected_revision: int = Field(ge=1)
    environment_requirements: list[EnvironmentRequirement] | None = Field(
        default=None, max_length=16, exclude_if=lambda value: value is None,
    )


class LessonRequestInput(Contract):
    expected_plan_revision: int = Field(ge=1)
    node_key: NodeKey
    instruction: str = Field(min_length=1, max_length=4000)

    @field_validator("instruction", mode="before")
    @classmethod
    def trim_instruction(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class LessonRequest(Contract):
    id: UUID
    plan_id: UUID
    plan_revision: int
    node_key: NodeKey
    instruction: str


class LessonSection(Contract):
    heading: ShortText
    explanation: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    code_example: str
    source_refs: list[SourceRef]
    material_citations: list[MaterialCitation] = Field(default_factory=list)

    @model_validator(mode="after")
    def supported_section(self) -> Self:
        if not self.source_refs and not self.material_citations:
            raise ValueError("A lesson section needs an exact source or material citation")
        citations = [citation_key(c) for c in self.material_citations]
        if len(set(citations)) != len(citations):
            raise ValueError("Repeated material citations are not allowed")
        return self


class LessonDocument(Contract):
    title: ShortText
    introduction: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]
    sections: list[LessonSection] = Field(min_length=1)
    recall_prompts: list[ShortText] = Field(min_length=1)


class GeneratedLesson(Contract):
    id: UUID
    plan_id: UUID
    plan_revision: int
    node_key: NodeKey
    document: LessonDocument
    sources: list[Material]
    created_at: datetime


class NodeProgress(Contract):
    plan_id: UUID
    plan_revision: int
    node_key: NodeKey
    evidence_gate_id: UUID
    completed_at: datetime
    capability: str = "concept_choice"
