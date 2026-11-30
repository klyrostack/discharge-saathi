import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  ApiError,
  fetchDashboard,
  fetchHealth,
  resetDemoSession,
} from "../api/client";
import type {
  DashboardSnapshot,
  HealthResponse,
  LanguageMode,
  VoiceTurnResponse,
} from "../types/care";

export const DEFAULT_PATIENT_ID = "demo-ramesh-68";
export const DEFAULT_LANGUAGE_MODE: LanguageMode = "auto";
export const SESSION_STORAGE_KEY = "dischargesaathi.session.v1";

export type ConnectionStatus = "checking" | "connected" | "offline";

interface CachedSessionPayload {
  patientId: string;
  preferredLanguage: LanguageMode;
  dashboard: DashboardSnapshot | null;
}

const VALID_LANGUAGES: ReadonlySet<string> = new Set([
  "auto",
  "hinglish",
  "urdu",
  "hindi",
  "english",
]);

function isValidDashboardSnapshot(value: unknown): value is DashboardSnapshot {
  if (!value || typeof value !== "object") {
    return false;
  }
  const candidate = value as Partial<DashboardSnapshot>;
  return (
    Boolean(candidate.patient) &&
    typeof candidate.patient?.id === "string" &&
    typeof candidate.patient?.display_name === "string" &&
    Array.isArray(candidate.medication_schedule) &&
    Array.isArray(candidate.device_rules) &&
    Array.isArray(candidate.alerts)
  );
}

function readCachedSession(): CachedSessionPayload {
  try {
    const raw = globalThis.localStorage?.getItem(SESSION_STORAGE_KEY);
    if (!raw) {
      return {
        patientId: DEFAULT_PATIENT_ID,
        preferredLanguage: DEFAULT_LANGUAGE_MODE,
        dashboard: null,
      };
    }
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    const patientId =
      typeof parsed.patientId === "string" && parsed.patientId.trim()
        ? parsed.patientId.trim()
        : DEFAULT_PATIENT_ID;
    const preferredLanguage =
      typeof parsed.preferredLanguage === "string" &&
      VALID_LANGUAGES.has(parsed.preferredLanguage)
        ? (parsed.preferredLanguage as LanguageMode)
        : DEFAULT_LANGUAGE_MODE;
    const dashboard = isValidDashboardSnapshot(parsed.dashboard)
      ? parsed.dashboard
      : null;
    return { patientId, preferredLanguage, dashboard };
  } catch {
    return {
      patientId: DEFAULT_PATIENT_ID,
      preferredLanguage: DEFAULT_LANGUAGE_MODE,
      dashboard: null,
    };
  }
}

function writeCachedSession(payload: CachedSessionPayload): void {
  try {
    globalThis.localStorage?.setItem(SESSION_STORAGE_KEY, JSON.stringify(payload));
  } catch {
    // Ignore storage quota / private-browsing errors so the UI never crashes.
  }
}

export function clearStoredSessionCache(): void {
  try {
    globalThis.localStorage?.removeItem(SESSION_STORAGE_KEY);
  } catch {
    // Ignore storage errors safely.
  }
}

export interface CareSessionContextValue {
  patientId: string;
  preferredLanguage: LanguageMode;
  dashboard: DashboardSnapshot | null;
  latestVoiceTurn: VoiceTurnResponse | null;
  health: HealthResponse | null;
  connectionStatus: ConnectionStatus;
  isLoadingDashboard: boolean;
  isResetting: boolean;
  lastError: string | null;
  setPreferredLanguage: (language: LanguageMode) => void;
  setPatientId: (patientId: string) => void;
  setDashboardSnapshot: (snapshot: DashboardSnapshot) => void;
  setLatestVoiceTurn: (turn: VoiceTurnResponse | null) => void;
  refreshHealth: (signal?: AbortSignal) => Promise<boolean>;
  refreshDashboard: (
    targetPatientId?: string,
    signal?: AbortSignal,
  ) => Promise<DashboardSnapshot | null>;
  resetDemoAndSync: () => Promise<boolean>;
  clearLocalCache: () => void;
}

const CareSessionContext = createContext<CareSessionContextValue | null>(null);

export interface CareSessionProviderProps {
  children: ReactNode;
  initialPatientId?: string;
}

export function CareSessionProvider({
  children,
  initialPatientId,
}: CareSessionProviderProps) {
  const initialCache = useMemo(() => readCachedSession(), []);

  const [patientId, setPatientIdState] = useState<string>(
    initialPatientId ?? initialCache.patientId,
  );
  const [preferredLanguage, setPreferredLanguageState] = useState<LanguageMode>(
    initialCache.preferredLanguage,
  );
  const [dashboard, setDashboard] = useState<DashboardSnapshot | null>(
    initialCache.dashboard,
  );
  const [latestVoiceTurn, setLatestVoiceTurnState] =
    useState<VoiceTurnResponse | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [connectionStatus, setConnectionStatus] =
    useState<ConnectionStatus>("checking");
  const [isLoadingDashboard, setIsLoadingDashboard] = useState<boolean>(false);
  const [isResetting, setIsResetting] = useState<boolean>(false);
  const [lastError, setLastError] = useState<string | null>(null);

  useEffect(() => {
    writeCachedSession({ patientId, preferredLanguage, dashboard });
  }, [patientId, preferredLanguage, dashboard]);

  const setPreferredLanguage = useCallback((language: LanguageMode) => {
    setPreferredLanguageState(language);
  }, []);

  const setPatientId = useCallback((nextId: string) => {
    const cleaned = nextId.trim();
    if (cleaned) {
      setPatientIdState(cleaned);
    }
  }, []);

  const setDashboardSnapshot = useCallback((snapshot: DashboardSnapshot) => {
    setDashboard(snapshot);
    setPatientIdState(snapshot.patient.id);
    setLastError(null);
  }, []);

  const setLatestVoiceTurn = useCallback((turn: VoiceTurnResponse | null) => {
    setLatestVoiceTurnState(turn);
    if (turn) {
      setDashboard(turn.dashboard);
      setPatientIdState(turn.dashboard.patient.id);
      setConnectionStatus("connected");
      setLastError(null);
    }
  }, []);

  const refreshHealth = useCallback(async (signal?: AbortSignal): Promise<boolean> => {
    try {
      const response = await fetchHealth(signal);
      setHealth(response);
      const isOnline = response.database === "ok";
      setConnectionStatus(isOnline ? "connected" : "offline");
      return isOnline;
    } catch (error) {
      if (error instanceof ApiError && error.code === "ABORTED") {
        return false;
      }
      setHealth(null);
      setConnectionStatus("offline");
      return false;
    }
  }, []);

  const refreshDashboard = useCallback(
    async (
      targetPatientId?: string,
      signal?: AbortSignal,
    ): Promise<DashboardSnapshot | null> => {
      const idToLoad = (targetPatientId ?? patientId).trim() || DEFAULT_PATIENT_ID;
      setIsLoadingDashboard(true);
      try {
        const snapshot = await fetchDashboard(idToLoad, signal);
        setDashboard(snapshot);
        setConnectionStatus((prev) => (prev === "offline" ? "connected" : prev));
        setLastError(null);
        return snapshot;
      } catch (error) {
        if (error instanceof ApiError && error.code === "ABORTED") {
          return null;
        }
        const message =
          error instanceof Error ? error.message : "Failed to load patient dashboard.";
        setLastError(message);
        if (error instanceof ApiError && (error.isNetworkError || error.isTimeout)) {
          setConnectionStatus("offline");
        }
        return null;
      } finally {
        setIsLoadingDashboard(false);
      }
    },
    [patientId],
  );

  const resetDemoAndSync = useCallback(async (): Promise<boolean> => {
    setIsResetting(true);
    try {
      const snapshot = await resetDemoSession();
      setDashboard(snapshot);
      setLatestVoiceTurnState(null);
      setPatientIdState(snapshot.patient.id);
      setConnectionStatus("connected");
      setLastError(null);
      return true;
    } catch (error) {
      const message =
        error instanceof Error ? error.message : "Failed to reset demo session.";
      setLastError(message);
      if (error instanceof ApiError && (error.isNetworkError || error.isTimeout)) {
        setConnectionStatus("offline");
      }
      return false;
    } finally {
      setIsResetting(false);
    }
  }, []);

  const clearLocalCache = useCallback(() => {
    clearStoredSessionCache();
    setPatientIdState(DEFAULT_PATIENT_ID);
    setPreferredLanguageState(DEFAULT_LANGUAGE_MODE);
    setDashboard(null);
    setLatestVoiceTurnState(null);
    setLastError(null);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void refreshHealth(controller.signal);
    void refreshDashboard(patientId, controller.signal);
    return () => controller.abort();
  }, [patientId, refreshDashboard, refreshHealth]);

  const value = useMemo<CareSessionContextValue>(
    () => ({
      patientId,
      preferredLanguage,
      dashboard,
      latestVoiceTurn,
      health,
      connectionStatus,
      isLoadingDashboard,
      isResetting,
      lastError,
      setPreferredLanguage,
      setPatientId,
      setDashboardSnapshot,
      setLatestVoiceTurn,
      refreshHealth,
      refreshDashboard,
      resetDemoAndSync,
      clearLocalCache,
    }),
    [
      patientId,
      preferredLanguage,
      dashboard,
      latestVoiceTurn,
      health,
      connectionStatus,
      isLoadingDashboard,
      isResetting,
      lastError,
      setPreferredLanguage,
      setPatientId,
      setDashboardSnapshot,
      setLatestVoiceTurn,
      refreshHealth,
      refreshDashboard,
      resetDemoAndSync,
      clearLocalCache,
    ],
  );

  return (
    <CareSessionContext.Provider value={value}>{children}</CareSessionContext.Provider>
  );
}

export function useCareSession(): CareSessionContextValue {
  const ctx = useContext(CareSessionContext);
  if (!ctx) {
    throw new Error("useCareSession must be used inside a CareSessionProvider.");
  }
  return ctx;
}
