(() => {
    const map = document.querySelector('.knowledge-map[data-map-mode="ai"]');
    if (!map) return;

    const detail = map.querySelector('[data-map-detail]');
    if (!detail) return;

    const nodes = Array.from(map.querySelectorAll('.map-node[data-node-id]'));
    const edges = Array.from(map.querySelectorAll('.map-lines path[data-from-id]'));
    const cards = new Map(
        Array.from(detail.querySelectorAll('[data-detail-for]')).map((el) => [el.dataset.detailFor, el]),
    );
    let activeId = null;

    const clearSelection = () => {
        activeId = null;
        map.classList.remove('is-focusing');
        for (const node of nodes) {
            node.classList.remove('is-active', 'is-neighbor');
            if (node.hasAttribute('aria-expanded')) {
                node.setAttribute('aria-expanded', 'false');
            }
        }
        for (const edge of edges) {
            edge.classList.remove('is-active');
        }
        for (const card of cards.values()) {
            card.hidden = true;
        }
        detail.hidden = true;
    };

    const selectNode = (nodeId) => {
        const card = cards.get(nodeId);
        if (!card) return;
        if (activeId === nodeId) {
            clearSelection();
            return;
        }

        activeId = nodeId;
        map.classList.add('is-focusing');
        const neighbors = new Set();

        for (const edge of edges) {
            const connected = edge.dataset.fromId === nodeId || edge.dataset.toId === nodeId;
            edge.classList.toggle('is-active', connected);
            if (connected) {
                neighbors.add(edge.dataset.fromId === nodeId ? edge.dataset.toId : edge.dataset.fromId);
            }
        }

        for (const node of nodes) {
            const id = node.dataset.nodeId;
            const isActive = id === nodeId;
            node.classList.toggle('is-active', isActive);
            node.classList.toggle('is-neighbor', neighbors.has(id));
            if (node.hasAttribute('aria-expanded')) {
                node.setAttribute('aria-expanded', String(isActive));
            }
        }

        for (const [id, el] of cards.entries()) {
            el.hidden = id !== nodeId;
        }
        detail.hidden = false;
    };

    for (const node of nodes) {
        if (node.dataset.fallback === 'true') continue;
        node.addEventListener('click', (event) => {
            if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
                return;
            }
            const nodeId = node.dataset.nodeId;
            if (!cards.has(nodeId)) return;
            event.preventDefault();
            selectNode(nodeId);
        });
    }

    detail.addEventListener('click', (event) => {
        const closeBtn = event.target.closest('.map-detail-close');
        if (closeBtn) {
            const prevNode = nodes.find((n) => n.dataset.nodeId === activeId);
            clearSelection();
            if (prevNode) prevNode.focus();
            return;
        }
        const jumpBtn = event.target.closest('[data-jump-node]');
        if (jumpBtn) {
            const targetId = jumpBtn.dataset.jumpNode;
            if (targetId && cards.has(targetId)) {
                selectNode(targetId);
            }
        }
    });

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && activeId) {
            const prevNode = nodes.find((n) => n.dataset.nodeId === activeId);
            clearSelection();
            if (prevNode) prevNode.focus();
        }
    });
})();
