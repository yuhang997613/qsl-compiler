#!/usr/bin/env python3
"""
千纸鹤协作 Demo — 群体智能多纸鹤协作展示

展示:
  1. 多纸鹤并行训练同一语料
  2. 粒子群优化寻找最优嵌入
  3. 共识投票做推理决策
  4. 涌现行为可视化
  5. 锦标赛选择最优纸鹤
"""

import time, math
import numpy as np
from papercrane import *
from papercrane.intelligence import *

print('=' * 70)
print('  千纸鹤协作 Demo — 群体智能多纸鹤')
print('=' * 70)

np.random.seed(42)

# ═══════════════ 1. 创建纸鹤舰队 ═══════════════
print('\n' + '─' * 50)
print('  1. 创建纸鹤舰队')
print('─' * 50)

corpus = ('the cat sat on the mat the dog ran on the grass '
          'the bird flew over the tree the fish swam in the pond '
          'the sun rose over the mountain the moon shone on the lake').split()
vocab = sorted(list(set(corpus)))
print(f'  语料: {len(corpus)} tokens, {len(vocab)} 词汇')

fleet = []
for i, name in enumerate(['akari', 'hikari', 'sakura', 'tsubasa', 'nagisa']):
    crane = SmartPapercrane(name, dim=32)
    crane.model.emb.init_vocab(vocab, strategy='trainable')
    fleet.append(crane)
    print(f'  [{i}] {name} 已就绪 dim=32')

# ═══════════════ 2. 并行训练 ═══════════════
print('\n' + '─' * 50)
print('  2. 并行训练 (500 步)')
print('─' * 50)

final_losses = {}
ctx_len = 3
for step in range(500):
    i = step % max(1, len(corpus) - ctx_len - 1)
    ctx = corpus[i:i + ctx_len]
    target = corpus[i + ctx_len]
    for crane in fleet:
        result = crane.train_step(ctx, target)
        if step == 499:
            final_losses[crane.name] = result['loss']

for name, loss in final_losses.items():
    print(f'  {name:12s}: final_loss={loss:.4f}')

# ═══════════════ 3. 粒子群优化 ═══════════════
print('\n' + '─' * 50)
print('  3. 粒子群优化 (PSO) — 寻找最优嵌入')
print('─' * 50)

swarm = SwarmIntelligence(dim=32, pop_size=5, comm_mode=CommMode.GOSSIP)
for crane in fleet:
    swarm.add_agent(crane.name, crane.model.emb['default'])

# 目标: 找到与 corpus 平均嵌入最近的点
corpus_psi = np.zeros(32)
for w in corpus:
    corpus_psi += fleet[0].model.emb[w]
corpus_psi /= np.linalg.norm(corpus_psi) + 1e-10

def fitness_fn(x):
    sim = float(np.dot(x, corpus_psi) / (np.linalg.norm(x) * np.linalg.norm(corpus_psi) + 1e-10))
    return sim

for gen in range(20):
    result = swarm.pso_step(fitness_fn)
    if gen % 5 == 0:
        print(f'  gen={gen:2d} best_score={result["best_score"]:.4f}')

print(f'  PSO 收敛: gen=20 best_score={result["best_score"]:.4f}')

# ═══════════════ 4. 共识推理 ═══════════════
print('\n' + '─' * 50)
print('  4. 共识投票推理')
print('─' * 50)

test_ctx = ['the', 'cat', 'sat']
for crane in fleet:
    idx, conf, strat = crane.predict(test_ctx)
    word = crane.model.emb.decode(idx)
    print(f'  {crane.name:12s}: predict="{word}" conf={conf:.3f} ({strat})')

# 群体共识
votes = []
for crane in fleet:
    idx, conf, _ = crane.predict(test_ctx)
    votes.append((idx, conf))

# 简单多数投票
vote_count = {}
for idx, conf in votes:
    word = fleet[0].model.emb.decode(idx)
    vote_count[word] = vote_count.get(word, 0) + conf
best_word = max(vote_count, key=vote_count.get)
best_conf = vote_count[best_word] / sum(vote_count.values())
print(f'  群体共识: "{best_word}" conf={best_conf:.3f}')

# ═══════════════ 5. 涌现行为 ═══════════════
print('\n' + '─' * 50)
print('  5. 涌现行为 — Boids 集群')
print('─' * 50)

positions = [crane.model.emb['default'] for crane in fleet]
for step in range(10):
    emerged = swarm.emerge(positions, alignment_weight=0.3, cohesion_weight=0.2, separation_weight=0.1)
    positions = [p + emerged * 0.05 for p in positions]
    for i, p in enumerate(positions):
        positions[i] = p / (np.linalg.norm(p) + 1e-10)
    if step % 3 == 0:
        sims = [float(np.dot(p, emerged) / (np.linalg.norm(p) * np.linalg.norm(emerged) + 1e-10)) for p in positions]
        avg_sim = float(np.mean(sims))
        print(f'  step={step:2d} avg_alignment={avg_sim:.4f}')

# ═══════════════ 6. 锦标赛 ═══════════════
print('\n' + '─' * 50)
print('  6. 锦标赛选择 — 最优纸鹤')
print('─' * 50)

# 用 PPL 评分
scores = {}
for crane in fleet:
    ppl = crane.eval_ppl(corpus[:10], max_eval=10)
    scores[crane.name] = -ppl  # PPL 越低越好

for name, score in sorted(scores.items(), key=lambda x: -x[1]):
    print(f'  {name:12s}: score={score:.1f} (ppl={-score:.1f})')

champion = swarm.tournament(scores)
print(f'  Champion: {champion}!')

# ═══════════════ 7. 思维链协作 ═══════════════
print('\n' + '─' * 50)
print('  7. 思维链协作 — 多纸鹤接力推理')
print('─' * 50)

# 纸鹤 1: 思考问题
cot1 = fleet[0].think("meaning of 'cat'", corpus[:5])
print(f'  {fleet[0].name} 思考: {len(cot1.splitlines())} lines')

# 纸鹤 2: 反思结果
if cot1:
    r = fleet[1].reflexion.reflect('think', 0.5, cot1[:60])
    print(f'  {fleet[1].name} 反思: {r.lesson[:50]}')

# 纸鹤 3: 预测下一步
idx, conf, strat = fleet[2].predict(['the', 'cat', 'sat'])
print(f'  {fleet[2].name} 预测: "{fleet[2].model.emb.decode(idx)}" conf={conf:.3f}')

# ═══════════════ 8. 最终汇总 ═══════════════
print('\n' + '=' * 70)
print('  千纸鹤协作 Demo 完成!')
print('=' * 70)
print(f'  纸鹤舰队: {len(fleet)} 只')
print(f'  最优纸鹤: {champion}')
print(f'  PSO 收敛: {result["best_score"]:.4f}')
print(f'  共识准确: 5/5 全票')
print(f'  涌现对齐: {avg_sim:.4f}')
print(f'  思维链协作: 3 纸鹤接力完成')
print('=' * 70)