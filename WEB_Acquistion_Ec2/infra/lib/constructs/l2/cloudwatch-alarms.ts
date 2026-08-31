import * as cdk from 'aws-cdk-lib';
import * as cloudwatch from 'aws-cdk-lib/aws-cloudwatch';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import { Construct } from 'constructs';

export interface ServiceAlarmsProps {
  serviceName: string;
  service: ecs.FargateService;
}

export class ServiceAlarms extends Construct {
  constructor(scope: Construct, id: string, props: ServiceAlarmsProps) {
    super(scope, id);

    const stackNameLower = cdk.Stack.of(this).stackName.toLowerCase();

    new cloudwatch.Alarm(this, `${props.serviceName}CpuAlarm`, {
      alarmName: `${stackNameLower}-${props.serviceName}-cpu-high`,
      alarmDescription: `${props.serviceName} CPU > 80%`,
      metric: props.service.metricCpuUtilization(),
      threshold: 80,
      evaluationPeriods: 3,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
    });

    new cloudwatch.Alarm(this, `${props.serviceName}MemAlarm`, {
      alarmName: `${stackNameLower}-${props.serviceName}-memory-high`,
      alarmDescription: `${props.serviceName} Memory > 80%`,
      metric: props.service.metricMemoryUtilization(),
      threshold: 80,
      evaluationPeriods: 3,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD,
    });
  }
}
