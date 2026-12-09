
"use client";

import { useState, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MessageSquare, Plus, Trash2, Loader2, Search } from "lucide-react";
import { api } from "@/lib/store";
import { cn } from "@/lib/utils";
import { formatDistanceToNow } from "date-fns";
import { es } from "date-fns/locale";

interface ChatSession {
    id: string;
    title: string;
    director: string;
    updated_at: string;
}

interface ChatHistorySidebarProps {
    currentSessionId: string | null;
    onSelectSession: (sessionId: string) => void;
    onNewChat: () => void;
    className?: string;
}

export function ChatHistorySidebar({
    currentSessionId,
    onSelectSession,
    onNewChat,
    className
}: ChatHistorySidebarProps) {
    const [sessions, setSessions] = useState<ChatSession[]>([]);
    const [isLoading, setIsLoading] = useState(true);
    const [query, setQuery] = useState("");

    const fetchHistory = async () => {
        try {
            const response = await api.get("/chat/history/current", { params: { q: query.trim() } });
            const list = Array.isArray(response.data) ? response.data : (response.data?.sessions || []);
            setSessions(list);
        } catch (error) {
            console.error("Error fetching history:", error);
        } finally {
            setIsLoading(false);
        }
    };

    useEffect(() => {
        // Debounce so typing does not fire one search per keystroke.
        const t = setTimeout(fetchHistory, query ? 300 : 0);
        return () => clearTimeout(t);
    }, [currentSessionId, query]); // Refetch when session changes (e.g. title update)

    const handleDelete = async (e: React.MouseEvent, id: string) => {
        e.stopPropagation();
        if (!confirm("¿Borrar esta conversación? No se puede deshacer.")) return;

        try {
            await api.delete(`/chat/session/${id}`);
            setSessions(prev => prev.filter(s => s.id !== id));
            if (currentSessionId === id) {
                onNewChat();
            }
        } catch (error) {
            console.error("Error deleting session:", error);
        }
    };

    return (
        <div className={cn("flex flex-col h-full border-r bg-card/50", className)}>
            <div className="p-4 border-b">
                <Button
                    onClick={onNewChat}
                    className="w-full justify-start gap-2"
                    variant={!currentSessionId ? "secondary" : "default"}
                >
                    <Plus className="h-4 w-4" />
                    Nueva Consulta
                </Button>
                <div className="relative mt-3">
                    <Search className="absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                    <Input
                        type="search"
                        value={query}
                        onChange={(e) => setQuery(e.target.value)}
                        placeholder="Buscar en el historial..."
                        aria-label="Buscar en el historial"
                        className="pl-8 h-9"
                    />
                </div>
            </div>

            {/* Plain scroll container: Radix ScrollArea lays content out as a table, which let long titles push the delete button out of view. */}
            <div className="flex-1 min-h-0 overflow-y-auto">
                <div className="p-2 space-y-1">
                    {isLoading ? (
                        <div className="flex justify-center p-4">
                            <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                        </div>
                    ) : sessions.length === 0 ? (
                        <div className="text-center p-4 text-xs text-muted-foreground">
                            {query.trim() ? "Sin resultados para esa búsqueda." : "No hay historial reciente."}
                        </div>
                    ) : (
                        sessions.map((session) => (
                            <div
                                key={session.id}
                                onClick={() => onSelectSession(session.id)}
                                className={cn(
                                    "group flex items-center justify-between p-3 rounded-lg text-sm cursor-pointer transition-colors hover:bg-muted/50",
                                    currentSessionId === session.id ? "bg-muted font-medium" : "text-muted-foreground"
                                )}
                            >
                                <div className="flex min-w-0 flex-1 items-center gap-3">
                                    <MessageSquare className="h-4 w-4 shrink-0 opacity-70" />
                                    <div className="flex min-w-0 flex-col">
                                        <span className="truncate">{session.title || "Nueva Conversación"}</span>
                                        <span className="text-[10px] opacity-70">
                                            {formatDistanceToNow(new Date(session.updated_at), { addSuffix: true, locale: es })}
                                        </span>
                                    </div>
                                </div>
                                <Button
                                    variant="ghost"
                                    size="icon"
                                    className="h-8 w-8 shrink-0 md:h-6 md:w-6 md:opacity-0 md:group-hover:opacity-100 focus-visible:opacity-100 transition-opacity"
                                    aria-label="Borrar conversación"
                                    onClick={(e) => handleDelete(e, session.id)}
                                >
                                    <Trash2 className="h-3 w-3 text-muted-foreground hover:text-destructive" />
                                </Button>
                            </div>
                        ))
                    )}
                </div>
            </div>
        </div>
    );
}
