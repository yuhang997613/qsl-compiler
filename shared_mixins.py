#!/usr/bin/env python3
"""
WeaveSummer 共享 Mixin 类 — 消除 dual_domain_bridge 和 tunneling_closed_loop 重复方法

提供:
  - PhysicalDetailMixin  — 物理细节报告 (physical_detail_*)
  - PerformanceEvalMixin — 性能评估报告 (performance_evaluation_*)
"""

from typing import Dict


class PhysicalDetailMixin:
    """物理细节报告共享方法"""

    @staticmethod
    def _get_physical_engine():
        from physical_detail_engine import PhysicalDetailEngine
        return PhysicalDetailEngine()

    def physical_detail_report(self) -> str:
        engine = self._get_physical_engine()
        return engine.full_physical_report()

    def physical_detail_summary(self) -> Dict:
        engine = self._get_physical_engine()
        return engine.physical_summary_dict()

    def physical_detail_layer(self, layer_name: str) -> str:
        engine = self._get_physical_engine()
        layer_map = {
            "material_stack": engine.material_stack_report,
            "band_structure": engine.band_structure_report,
            "photoelectric": engine.photoelectric_excitation_report,
            "em_control": engine.em_control_report,
            "tunneling": engine.tunneling_transport_report,
            "coupled_physics": engine.coupled_physics_report,
            "noise": engine.noise_analysis_report,
        }
        if layer_name in layer_map:
            return layer_map[layer_name]()
        return f"Unknown layer: {layer_name}. Available: {list(layer_map.keys())}"


class PerformanceEvalMixin:
    """性能评估报告共享方法"""

    @staticmethod
    def _get_perf_evaluator():
        from performance_evaluator import PerformanceEvaluator
        return PerformanceEvaluator()

    def performance_evaluation(self,
                                pure_result: Dict = None,
                                photo_result: Dict = None) -> Dict:
        evaluator = self._get_perf_evaluator()
        return evaluator.full_evaluation(
            pure_result=pure_result,
            photo_result=photo_result,
        )

    def performance_evaluation_report(self,
                                       pure_result: Dict = None,
                                       photo_result: Dict = None) -> str:
        evaluator = self._get_perf_evaluator()
        eval_data = evaluator.full_evaluation(
            pure_result=pure_result,
            photo_result=photo_result,
        )
        return evaluator.evaluation_report(eval_data)

    def performance_evaluation_summary(self,
                                        pure_result: Dict = None,
                                        photo_result: Dict = None) -> Dict:
        evaluator = self._get_perf_evaluator()
        eval_data = evaluator.full_evaluation(
            pure_result=pure_result,
            photo_result=photo_result,
        )
        return evaluator.summary_dict(eval_data)