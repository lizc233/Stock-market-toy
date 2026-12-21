import React from "react";

type PanelProps = {
    title?: string;
    sub?: React.ReactNode;
    action?: React.ReactNode;
    className?: string;
    bodyClassName?: string;
    children: React.ReactNode;
};

// Concentric hatch shell: a recessed hatched frame holding one raised card.
const Panel = ({ title, sub, action, className, bodyClassName, children }: PanelProps) => (
    <section className={['hatch', className].filter(Boolean).join(' ')}>
        {title && (
            <div className="section-head">
                <div className="min-w-0">
                    <h2 className="section-title">{title}</h2>
                    {sub && <p className="section-sub">{sub}</p>}
                </div>
                {action}
            </div>
        )}
        <div className={['card', bodyClassName].filter(Boolean).join(' ')}>{children}</div>
    </section>
);

export default Panel;
