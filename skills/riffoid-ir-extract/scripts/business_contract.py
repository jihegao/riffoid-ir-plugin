"""Versioned SIMLOX-derived business object/field contract, not an execution plan."""

# Every entry is an ordered correspondence to the catalog fields for that table.
# Source field codes are retained in schema annotations and the projection ledger.
CONTRACT = {
 'MissionType': ('mission_types','mission_type_id description duration duration_distribution_id standard_aircraft_count minimum_aircraft_count advance_notice success_point outbound_ratio return_ratio'),
 'MissionSystem': ('mission_equipment_requirements','mission_type_id system_id priority standard_aircraft_count minimum_aircraft_count'),
 'OperationProfile': ('operation_profile_entries','profile_id child_profile_or_mission_id start_time trigger_type trigger_count trigger_count_distribution_id trigger_period'),
 'Operations': ('operations_assignments','unit_or_station_id profile_id'),
 'Unit': ('units','unit_id description station_id'),
 'System': ('systems','system_id description failure_rate operating_basis system_group_id base_system_id configuration_base_system_id'),
 'SystemDeployment': ('system_deployments','system_id unit_or_station_id quantity_per_location utilization_rate prelife_id'),
 'Prelife': ('prelife_profiles','prelife_id description materiel_id'),
 'PrelifeData': ('prelife_entries','prelife_id individual_id quantity initial_usage minimum_initial_usage operating_basis distribution_type'),
 'Item': ('items','item_id description item_type item_group_id failure_rate operating_basis application_factor'),
 'ItemStructure': ('item_installations','item_id parent_materiel_id quantity_per_parent environment_factor no_fault_found_factor no_fault_found_turnaround'),
 'SystemStructure': ('system_compositions','child_system_id parent_system_id quantity_per_parent'),
 'MaterielPosition': ('materiel_positions','position_id description'),
 'MaterielStructure': ('materiel_compositions','child_materiel_or_position_id parent_materiel_or_position_id quantity_per_parent'),
 'ItemFailureRate': ('item_failure_rates','item_id operating_basis failure_rate'),
 'SystemFailureRate': ('system_failure_rates','system_id operating_basis failure_rate'),
 'FailureMode': ('failure_modes','failure_mode_id description materiel_id frequency operating_basis criticality_factor'),
 'FailureModeFrequency': ('failure_mode_frequencies','failure_mode_id operating_basis frequency'),
 'RBDSeries': ('series_blocks','block_id description'),
 'RBDSeriesStructure': ('series_block_components','parent_block_id child_materiel_or_block_id operating_mode_id quantity_per_block'),
 'RBDParallel': ('parallel_blocks','block_id description required_child_count operating_child_count switchover_time online_maintenance'),
 'RBDParallelStructure': ('parallel_block_components','parent_block_id child_materiel_or_block_id operating_mode_id quantity_per_block priority'),
 'RBDTree': ('reliability_trees','tree_block_id description required_child_count'),
 'RBDTreeStructure': ('reliability_tree_components','tree_block_id parent_block_id child_block_id quantity_per_parent'),
 'Redundancy': ('redundancy_definitions','redundancy_link_id system_id link_count required_link_count active_passive_mode switchover_time'),
 'RedundancyLink': ('redundancy_link_items','redundancy_link_id item_id quantity_per_link'),
 'MissionPreparation': ('mission_preparations','mission_type_id system_id station_id duration task_id duration_distribution_id'),
 'MissionTurnround': ('mission_turnarounds','mission_type_id system_id station_id duration task_id duration_distribution_id'),
 'SystemRepair': ('system_repairs','system_or_group_id station_or_group_id direct_repair_turnaround child_replacement_turnaround direct_repair_task_id child_replacement_task_id direct_repair_distribution_id child_replacement_distribution_id'),
 'ItemRepair': ('item_repairs','item_or_group_id station_group_or_variant_id direct_repair_turnaround child_replacement_turnaround direct_repair_task_id child_replacement_task_id direct_repair_distribution_id child_replacement_distribution_id'),
 'CMLocation': ('corrective_maintenance_rules','failure_mode_or_wildcard_id system_or_item_id station_group_or_variant_id turnaround task_id duration_distribution_id'),
 'MaterielPM': ('preventive_maintenance_rules','preventive_id materiel_id interval operating_basis advance_ratio delay_ratio'),
 'PMLocation': ('preventive_maintenance_locations','preventive_or_wildcard_id system_or_item_id station_group_or_variant_id turnaround task_id duration_distribution_id'),
 'Tasks': ('tasks','task_id description category_id level_id'),
 'TaskBreakDown': ('task_steps','task_id sequence step_type_id duration duration_distribution_id'),
 'TimeDistributions': ('time_distribution_components','distribution_id probability_factor base_distribution parameter_1 parameter_2 parameter_3'),
 'Station': ('stations','station_id description station_type quantity station_group_id organizational_level level_index'),
 'StationStructure': ('station_support_relationships','child_station_id parent_station_id time_from_parent time_to_parent demand_fraction'),
 'StationVariant': ('station_variants','station_variant_id base_station_id'),
 'Resource': ('resources','resource_id description resource_type'),
 'ResourceAllocation': ('resource_allocations','allocation_point_id resource_id station_or_group_id quantity'),
 'ResourceStationData': ('resource_station_parameters','resource_id station_or_group_id mean_time_between_failures failure_time_basis mean_downtime downtime_distribution_id shift_id'),
 'TaskResource': ('task_resource_requirements','task_id resource_id quantity requirement_probability alternative_resource_id'),
 'SubTaskResource': ('task_step_resource_requirements','task_id sequence resource_id quantity requirement_probability alternative_resource_id'),
 'StockAllocation': ('stock_allocations','allocation_point_id item_id station_id stock_size reorder_quantity additional_initial_stock initial_on_hand'),
}


def compile_contract(catalog):
    tables = {t['name']: t for t in catalog['tables']}
    if set(tables) != set(CONTRACT):
        raise ValueError('字段目录与 Business IR 对象合同不一致')
    result = {}
    for table, (collection, names) in CONTRACT.items():
        native = tables[table]['fields']
        names = names.split()
        if len(names) != len(native) or len(set(names)) != len(names):
            raise ValueError(f'{table} 字段映射数量或名称不正确')
        result[table] = {'collection': collection, 'grain': tables[table]['grain'],
                         'relationship': tables[table]['relationship'],
                         'fields': {f['name']: {'name': name, 'meaning': f['meaning'], 'metadata': f['metadata']}
                                    for f, name in zip(native, names)}}
    if len({c['collection'] for c in result.values()}) != len(result):
        raise ValueError('Business IR 对象集合名称重复')
    return result
