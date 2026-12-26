"use client";

import { useState, type KeyboardEvent, type ReactNode } from "react";
import {
  motion,
  AnimatePresence,
  LayoutGroup,
  useReducedMotion,
  type PanInfo,
} from "framer-motion";
import { cn } from "@/lib/utils";
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Grid3X3,
  Layers,
  LayoutList,
} from "lucide-react";

export type LayoutMode = "stack" | "grid" | "list";

export interface CardData {
  id: string;
  title: string;
  description: string;
  icon?: ReactNode;
  color?: string;
  count: number | null;
  countLabel?: string;
  notEvaluated?: boolean;
  severity?: "high" | "medium" | "low" | "neutral";
  badge?: string;
}

export interface MorphingCardStackProps {
  cards?: CardData[];
  className?: string;
  defaultLayout?: LayoutMode;
  selectedId?: string | null;
  onCardClick?: (card: CardData) => void;
}

const layoutIcons: Record<LayoutMode, typeof Layers> = {
  stack: Layers,
  grid: Grid3X3,
  list: LayoutList,
};

const layoutLabels: Record<LayoutMode, string> = {
  stack: "Stack",
  grid: "Grid",
  list: "List",
};

const SWIPE_THRESHOLD = 50;

const severityRing: Record<NonNullable<CardData["severity"]>, string> = {
  high: "border-red-400/35 hover:border-red-400/70",
  medium: "border-amber-400/30 hover:border-amber-400/65",
  low: "border-sky-400/30 hover:border-sky-400/65",
  neutral: "border-border hover:border-primary/55",
};

const severityCountBadge: Record<NonNullable<CardData["severity"]>, string> = {
  high: "bg-red-500/15 text-red-300 border-red-400/30",
  medium: "bg-amber-500/15 text-amber-300 border-amber-400/30",
  low: "bg-sky-500/15 text-sky-300 border-sky-400/30",
  neutral: "bg-secondary text-muted-foreground border-border",
};

export function MorphingCardStack({
  cards = [],
  className,
  defaultLayout = "grid",
  selectedId = null,
  onCardClick,
}: MorphingCardStackProps) {
  const [layout, setLayout] = useState<LayoutMode>(defaultLayout);
  const [expandedCard, setExpandedCard] = useState<string | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const [isDragging, setIsDragging] = useState(false);
  const reduceMotion = useReducedMotion();

  if (!cards || cards.length === 0) {
    return null;
  }

  const safeActiveIndex = activeIndex % cards.length;

  const handlePrev = () => {
    setActiveIndex((prev) => (prev - 1 + cards.length) % cards.length);
  };

  const handleNext = () => {
    setActiveIndex((prev) => (prev + 1) % cards.length);
  };

  const handleDragEnd = (
    _event: MouseEvent | TouchEvent | PointerEvent,
    info: PanInfo
  ) => {
    const { offset, velocity } = info;
    const swipe = Math.abs(offset.x) * velocity.x;

    if (offset.x < -SWIPE_THRESHOLD || swipe < -1000) {
      handleNext();
    } else if (offset.x > SWIPE_THRESHOLD || swipe > 1000) {
      handlePrev();
    }
    setIsDragging(false);
  };

  const getStackOrder = () => {
    const reordered: Array<CardData & { stackPosition: number }> = [];
    for (let i = 0; i < cards.length; i++) {
      const index = (safeActiveIndex + i) % cards.length;
      reordered.push({ ...cards[index], stackPosition: i });
    }
    return reordered.reverse();
  };

  const getLayoutStyles = (stackPosition: number) => {
    if (layout !== "stack") {
      return {
        top: 0,
        left: 0,
        zIndex: 1,
        rotate: 0,
        opacity: 1,
      };
    }
    const depth = Math.min(stackPosition, 3);
    return {
      top: depth * 8,
      left: depth * 7,
      zIndex: cards.length - stackPosition,
      rotate: reduceMotion ? 0 : (depth - 1) * 1.6,
      opacity: stackPosition > 3 ? 0 : Math.max(0.55, 1 - depth * 0.14),
    };
  };

  const containerStyles: Record<LayoutMode, string> = {
    stack: "relative h-[268px] w-full max-w-[360px] mx-auto",
    grid: "grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3.5",
    list: "flex flex-col gap-2.5",
  };

  const displayCards =
    layout === "stack"
      ? getStackOrder()
      : cards.map((c, i) => ({ ...c, stackPosition: i }));

  const activateCard = (card: CardData) => {
    if (isDragging) return;
    setExpandedCard((prev) => (prev === card.id ? null : card.id));
    onCardClick?.(card);
  };

  const handleCardKeyDown = (
    event: KeyboardEvent<HTMLDivElement>,
    card: CardData
  ) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      activateCard(card);
    }
  };

  return (
    <div className={cn("space-y-4", className)}>
      {/* Layout Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs font-mono uppercase tracking-[0.16em] text-muted-foreground">
          Select an issue category to inspect records
        </p>
        <div
          className="inline-flex items-center gap-1 rounded-xl border border-border bg-secondary/70 p-1"
          role="group"
          aria-label="Issue overview layout"
        >
          {(Object.keys(layoutIcons) as LayoutMode[]).map((mode) => {
            const Icon = layoutIcons[mode];
            const active = layout === mode;
            return (
              <button
                key={mode}
                type="button"
                aria-pressed={active}
                onClick={() => setLayout(mode)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors cursor-pointer",
                  active
                    ? "bg-primary text-primary-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground hover:bg-white/5"
                )}
                aria-label={`Switch to ${mode} layout`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{layoutLabels[mode]}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Cards Container */}
      <LayoutGroup>
        <motion.div layout className={containerStyles[layout]}>
          <AnimatePresence mode="popLayout">
            {displayCards.map((card) => {
              const styles = getLayoutStyles(card.stackPosition);
              const isExpanded =
                selectedId !== null
                  ? selectedId === card.id
                  : expandedCard === card.id;
              const isTopCard =
                layout === "stack" && card.stackPosition === 0;
              const sev = card.severity ?? "neutral";
              const countText = card.notEvaluated
                ? "Not Evaluated"
                : `${card.count ?? 0}${card.countLabel ? ` ${card.countLabel}` : ""}`;

              return (
                <motion.div
                  key={card.id}
                  layoutId={`mrclean-card-${card.id}`}
                  role="button"
                  tabIndex={
                    layout === "stack" && card.stackPosition > 0 ? -1 : 0
                  }
                  aria-label={`${card.title}: ${countText}. ${card.description}`}
                  initial={reduceMotion ? false : { opacity: 0, scale: 0.92 }}
                  animate={{
                    opacity: styles.opacity,
                    scale: isExpanded && layout !== "list" ? 1.02 : 1,
                    x: 0,
                    top: styles.top,
                    left: styles.left,
                    zIndex: styles.zIndex,
                    rotate: styles.rotate,
                  }}
                  exit={
                    reduceMotion
                      ? { opacity: 0 }
                      : { opacity: 0, scale: 0.9, x: -120 }
                  }
                  transition={
                    reduceMotion
                      ? { duration: 0.05 }
                      : { type: "spring", stiffness: 300, damping: 26 }
                  }
                  drag={isTopCard && !reduceMotion ? "x" : false}
                  dragConstraints={{ left: 0, right: 0 }}
                  dragElastic={0.65}
                  onDragStart={() => setIsDragging(true)}
                  onDragEnd={handleDragEnd}
                  whileDrag={{ scale: 1.02, cursor: "grabbing" }}
                  onClick={() => activateCard(card)}
                  onKeyDown={(e) => handleCardKeyDown(e, card)}
                  className={cn(
                    "group cursor-pointer rounded-2xl border bg-card p-4 transition-colors select-none focus-visible:outline-2 focus-visible:outline-primary focus-visible:outline-offset-2",
                    severityRing[sev],
                    layout === "stack" &&
                      "absolute w-[calc(100%-24px)] h-[228px] shadow-2xl",
                    layout === "stack" &&
                      isTopCard &&
                      "cursor-grab active:cursor-grabbing",
                    layout === "grid" &&
                      "flex flex-col justify-between min-h-[168px] w-full",
                    layout === "list" &&
                      "flex flex-col sm:flex-row sm:items-center justify-between gap-3 w-full",
                    isExpanded && "ring-2 ring-primary border-primary/70"
                  )}
                  style={{
                    backgroundColor: card.color || undefined,
                  }}
                >
                  <div
                    className={cn(
                      "flex items-start gap-3",
                      layout === "list" && "flex-1 items-center"
                    )}
                  >
                    {card.icon && (
                      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-secondary text-primary">
                        {card.icon}
                      </div>
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="font-semibold text-card-foreground truncate text-[15px]">
                          {card.title}
                        </h3>
                        {layout !== "list" && (
                          <span
                            className={cn(
                              "shrink-0 rounded-full border px-2.5 py-0.5 text-xs font-mono font-semibold tabular-nums",
                              card.notEvaluated
                                ? "bg-secondary text-muted-foreground border-border"
                                : severityCountBadge[sev]
                            )}
                          >
                            {card.notEvaluated ? "Not Evaluated" : card.count ?? 0}
                          </span>
                        )}
                      </div>
                      <p
                        className={cn(
                          "text-xs text-muted-foreground mt-1.5 leading-relaxed",
                          layout === "stack" && "line-clamp-3",
                          layout === "grid" && "line-clamp-2",
                          layout === "list" && "line-clamp-1"
                        )}
                      >
                        {card.description}
                      </p>
                    </div>
                  </div>

                  <div
                    className={cn(
                      "flex items-center justify-between gap-2 pt-3 mt-3 border-t border-white/8",
                      layout === "list" &&
                        "pt-0 mt-0 border-t-0 shrink-0 sm:gap-4"
                    )}
                  >
                    {layout === "list" && (
                      <span
                        className={cn(
                          "rounded-full border px-2.5 py-0.5 text-xs font-mono font-semibold tabular-nums",
                          card.notEvaluated
                            ? "bg-secondary text-muted-foreground border-border"
                            : severityCountBadge[sev]
                        )}
                      >
                        {countText}
                      </span>
                    )}
                    {layout !== "list" && (
                      <span className="text-[11px] font-mono text-muted-foreground">
                        {card.notEvaluated
                          ? "Column not selected"
                          : `${card.count ?? 0} ${card.countLabel ?? "records"}`}
                      </span>
                    )}
                    <span className="inline-flex items-center gap-1 text-xs font-medium text-primary group-hover:translate-x-0.5 transition-transform">
                      <span>{isTopCard ? "Inspect" : "Open"}</span>
                      <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </span>
                  </div>

                  {isTopCard && (
                    <div className="mt-1.5 text-center">
                      <span className="text-[10px] font-mono uppercase tracking-wider text-muted-foreground/60">
                        Swipe left/right or click to inspect
                      </span>
                    </div>
                  )}
                </motion.div>
              );
            })}
          </AnimatePresence>
        </motion.div>
      </LayoutGroup>

      {/* Stack Controls & Active Indicators */}
      {layout === "stack" && cards.length > 1 && (
        <div className="flex items-center justify-center gap-3 pt-1">
          <button
            type="button"
            onClick={handlePrev}
            aria-label="Previous issue card"
            className="grid h-8 w-8 place-items-center rounded-lg border border-border bg-card text-muted-foreground hover:text-foreground hover:border-primary/50 cursor-pointer"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <div className="flex items-center gap-1.5">
            {cards.map((card, index) => (
              <button
                key={card.id}
                type="button"
                onClick={() => setActiveIndex(index)}
                className={cn(
                  "h-1.5 rounded-full transition-all cursor-pointer",
                  index === safeActiveIndex
                    ? "w-5 bg-primary"
                    : "w-1.5 bg-muted-foreground/30 hover:bg-muted-foreground/60"
                )}
                aria-label={`Go to ${card.title} card`}
              />
            ))}
          </div>
          <button
            type="button"
            onClick={handleNext}
            aria-label="Next issue card"
            className="grid h-8 w-8 place-items-center rounded-lg border border-border bg-card text-muted-foreground hover:text-foreground hover:border-primary/50 cursor-pointer"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      )}
    </div>
  );
}

export const Component = MorphingCardStack;
export default MorphingCardStack;
