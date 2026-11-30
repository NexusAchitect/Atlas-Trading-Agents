export type Session = {
  email: string;
  verified: boolean;
  mfa_enabled: boolean;
  csrf_token: string;
};
export type Agent = {
  id: string;
  name: string;
  symbol: string;
  capital: string;
  state: string;
  mode: string;
  strategy_id: string;
};
export type Strategy = {
  id: string;
  name: string;
  version: string;
  code_hash: string;
  status: string;
  description: string;
};
export type Order = {
  id: string;
  symbol: string;
  quantity: string;
  price: string;
  state: string;
  created_at: string;
};
export type Position = {
  id: string;
  agent_id: string;
  symbol: string;
  quantity: string;
  cost: string;
};
export type Dashboard = {
  account: {
    cash: string;
    currency: string;
    mode: string;
    killed: boolean;
    max_order: string;
    max_exposure: string;
  };
  equity: string;
  exposure: string;
  orders: Order[];
  positions: Position[];
};
export type Profile = {
  answers: Record<string, string | number>;
  result: {
    eligible: boolean;
    tolerance_score: number;
    capacity_score: number;
    effective_score: number;
    region: string;
    modalities: string[];
  };
};
export type Broker = { id: string; status: string; capabilities: string[] };
export type SessionRow = { id: string; created_at: string; expires_at: string };
export type Audit = {
  verified: boolean;
  events: {
    id: string;
    sequence: number;
    kind: string;
    created_at: string;
    event_hash: string;
    payload: unknown;
  }[];
};
