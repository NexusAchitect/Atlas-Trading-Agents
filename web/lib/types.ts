import type { components, operations } from "./generated";

type JsonOk<T> = T extends {
  responses: { 200: { content: { "application/json": infer Body } } };
}
  ? Body
  : unknown;

export type Agent = components["schemas"]["AgentRow"];
export type Strategy = components["schemas"]["CatalogItem"];
export type Order = components["schemas"]["OrderRow"];
export type Position = components["schemas"]["PositionRow"];
export type Dashboard = components["schemas"]["DashboardView"];
export type Profile = components["schemas"]["ProfileView"];
/** Response of `GET /profile/questionnaire` and `POST /profile/questionnaire`. */
export type QuestionnaireResult = components["schemas"]["QuestionnaireView"];
export type Broker = components["schemas"]["BrokerRow"];
export type Audit = components["schemas"]["AuditView"];
export type Approval = components["schemas"]["ApprovalView"];
export type Lesson = components["schemas"]["LessonRow"];
export type LessonInput = components["schemas"]["LessonInput"];
export type LessonUpdate = components["schemas"]["LessonUpdate"];

/** OpenAPI leaves these identity responses unconstrained (`schema: {}`). */
export type SessionBody = JsonOk<operations["session_info_api_auth_session_get"]>;
export type SessionListBody = JsonOk<operations["sessions_api_auth_sessions_get"]>;
export type MfaConfirmBody = JsonOk<operations["mfa_confirm_api_auth_mfa_confirm_post"]>;

export type Session = {
  email: string;
  verified: boolean;
  mfa_enabled: boolean;
  csrf_token: string;
};

export type SessionRow = {
  id: string;
  created_at: string;
  expires_at: string;
};

/**
 * Hand-written: the backend declares `result` as a free dict, so the contract
 * does not type its keys. Nothing enforces this shape (older rows keep the
 * auditor reply as plain text); read it through `lib/research.ts`.
 */
export type AuditorVerdict = {
  verdict: "approve" | "reject";
  defects: string[];
};

export type ExperimentResult = {
  reasons?: string[];
  passed?: boolean;
  equity?: string;
  drawdown?: string;
  attempts?: number;
  windows?: number;
  regime?: string;
  detail?: string;
  strategy_id?: string;
  auditor?: AuditorVerdict;
};

/**
 * Row of `GET /research/experiments` and response of `POST /research/run` and
 * `POST /research/propose`. Queued rows come with an empty result.
 */
export type Experiment = components["schemas"]["ExperimentView"] & {
  result?: ExperimentResult | null;
};
export type ResearchInput = components["schemas"]["ResearchInput"];
export type ProposeInput = components["schemas"]["ProposeInput"];

/** Row of `GET /orders?mode=PAPER`. Decimals arrive as text. */
export type PaperOrder = components["schemas"]["OrderDetail"];
/** Response of `POST /orders/{id}/cancel`. */
export type OrderCancelResult = components["schemas"]["CancelView"];
export type PaperReconciliation = components["schemas"]["ReconciliationView"];
/** Returns are fractions of the entry notional per closed trade (0.01 = 1%). */
export type StrategyDrift = components["schemas"]["StrategyDriftView"];
/** Response of `GET /operation/paper`. */
export type PaperOperation = components["schemas"]["PaperOperationView"];
/** Response of `GET /operation/live`. */
export type LiveOperation = components["schemas"]["LiveOperationView"];
/** Response of `GET /capital`. */
export type CapitalView = components["schemas"]["CapitalView"];
export type StrategyGate = components["schemas"]["StrategyGateView"];
export type StepProposal = components["schemas"]["StepProposalView"];
export type StepDecision = components["schemas"]["StepDecisionView"];
export type LivePosition = components["schemas"]["LivePositionView"];
/** Response of `POST /risk/flatten`. */
export type FlattenResult = components["schemas"]["FlattenView"];

/**
 * Hand-written: the contract declares an order `state` as free text. These
 * are the values of `ORDER_STATES` in the backend model.
 */
export type PaperOrderState =
  | "QUEUED"
  | "SUBMITTED"
  | "PARTIAL"
  | "FILLED"
  | "REJECTED"
  | "EXPIRED"
  | "CANCELLED";

export type { components, operations, paths } from "./generated";
