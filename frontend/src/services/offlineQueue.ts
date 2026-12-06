import type { SyncBatchPayload, SyncBatchResponse, TriageLevel } from "../types/api";
import { syncOfflineBatch } from "./api";

const DB_NAME = "arogyapath_offline_queue";
const DB_VERSION = 1;
const STORE_HOUSEHOLDS = "pending_households";
const STORE_MEMBERS = "pending_members";
const STORE_CASES = "pending_triage_cases";

export interface PendingHousehold {
  client_id: string;
  household_code: string;
  district: string;
}

export interface PendingMember {
  client_id: string;
  household_id: string;
  pseudonym: string;
  age_years: number | null;
  sex: string | null;
  pregnancy_status: string | null;
}

export interface PendingTriageCase {
  client_id: string;
  member_id: string | null;
  language: string;
  raw_input: string;
  final_level: TriageLevel;
  reasons: string[];
  rule_hits: Array<{ rule_id: string; version: number }>;
  created_at: string;
}

function openQueueDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = window.indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_HOUSEHOLDS)) {
        db.createObjectStore(STORE_HOUSEHOLDS, { keyPath: "client_id" });
      }
      if (!db.objectStoreNames.contains(STORE_MEMBERS)) {
        db.createObjectStore(STORE_MEMBERS, { keyPath: "client_id" });
      }
      if (!db.objectStoreNames.contains(STORE_CASES)) {
        db.createObjectStore(STORE_CASES, { keyPath: "client_id" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function putRecord<T>(storeName: string, record: T): Promise<void> {
  const db = await openQueueDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(storeName, "readwrite");
    tx.objectStore(storeName).put(record);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}

async function getAllRecords<T>(storeName: string): Promise<T[]> {
  const db = await openQueueDb();
  const rows = await new Promise<T[]>((resolve, reject) => {
    const tx = db.transaction(storeName, "readonly");
    const req = tx.objectStore(storeName).getAll();
    req.onsuccess = () => resolve((req.result as T[]) || []);
    req.onerror = () => reject(req.error);
  });
  db.close();
  return rows;
}

async function deleteRecord(storeName: string, clientId: string): Promise<void> {
  const db = await openQueueDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(storeName, "readwrite");
    tx.objectStore(storeName).delete(clientId);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}

export function newClientUuid(): string {
  return crypto.randomUUID();
}

export async function enqueueHousehold(item: PendingHousehold): Promise<void> {
  await putRecord(STORE_HOUSEHOLDS, item);
}

export async function enqueueMember(item: PendingMember): Promise<void> {
  await putRecord(STORE_MEMBERS, item);
}

export async function enqueueTriageCase(item: PendingTriageCase): Promise<void> {
  await putRecord(STORE_CASES, item);
}

export async function getPendingQueue(): Promise<{
  households: PendingHousehold[];
  members: PendingMember[];
  triage_cases: PendingTriageCase[];
  totalCount: number;
}> {
  const [households, members, triage_cases] = await Promise.all([
    getAllRecords<PendingHousehold>(STORE_HOUSEHOLDS),
    getAllRecords<PendingMember>(STORE_MEMBERS),
    getAllRecords<PendingTriageCase>(STORE_CASES),
  ]);
  return {
    households,
    members,
    triage_cases,
    totalCount: households.length + members.length + triage_cases.length,
  };
}

export async function flushOfflineQueue(): Promise<SyncBatchResponse | null> {
  const queue = await getPendingQueue();
  if (queue.totalCount === 0) return null;

  const payload: SyncBatchPayload = {
    households: queue.households,
    members: queue.members,
    triage_cases: queue.triage_cases,
  };
  const resp = await syncOfflineBatch(payload);

  for (const res of resp.results) {
    if (res.status === "created" || res.status === "already_synced") {
      if (res.entity_type === "household") await deleteRecord(STORE_HOUSEHOLDS, res.client_id);
      if (res.entity_type === "member") await deleteRecord(STORE_MEMBERS, res.client_id);
      if (res.entity_type === "triage_case") await deleteRecord(STORE_CASES, res.client_id);
    }
  }
  return resp;
}
