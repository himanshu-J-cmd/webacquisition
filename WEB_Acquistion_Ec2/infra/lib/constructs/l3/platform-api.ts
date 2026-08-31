import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';
import { ORCHESTRATOR_PORT, PLATFORM_API_PORT, REDIS_PORT } from '../../config/constants';
import { ServiceAlarms } from '../l2/cloudwatch-alarms';
import { EcsServiceConstruct } from '../l2/ecs-service';
import { serviceContainerImage } from '../l2/service-image';

export interface PlatformApiProps {
  cluster: ecs.Cluster;
  apiKeysSecret: secretsmanager.ISecret;
  orchestratorSecurityGroup: ec2.ISecurityGroup;
  orchestratorServiceHost: string;
  redisSecurityGroup: ec2.ISecurityGroup;
  redisUrl: string;
  serviceConnectNamespace: string;
  serviceName: string;
  vpcSubnets?: ec2.SubnetSelection;
}

export class PlatformApi extends Construct {
  public readonly serviceConstruct: EcsServiceConstruct;

  constructor(scope: Construct, id: string, props: PlatformApiProps) {
    super(scope, id);

    this.serviceConstruct = new EcsServiceConstruct(this, 'PlatformApi', {
      cluster: props.cluster,
      serviceName: props.serviceName,
      image: serviceContainerImage('platform_api'),
      containerPort: PLATFORM_API_PORT,
      appProtocol: ecs.AppProtocol.http,
      cpu: 256,
      memoryLimitMiB: 512,
      healthCheckPath: '/health',
      vpcSubnets: props.vpcSubnets,
      serviceConnect: {
        namespace: props.serviceConnectNamespace,
      },
      environment: {
        REDIS_URL: props.redisUrl,
        ORCHESTRATOR_URL: `http://${props.orchestratorServiceHost}:8001`,
        DEFAULT_QUOTA: '10000',
        ENVIRONMENT: 'production',
        USE_SECRETS_MANAGER: 'true',
        SECRETS_MANAGER_SECRET_ID: props.apiKeysSecret.secretName,
        AWS_REGION: cdk.Stack.of(this).region,
      },
    });

    props.apiKeysSecret.grantRead(this.serviceConstruct);

    props.orchestratorSecurityGroup.addIngressRule(
      this.serviceConstruct.securityGroup,
      ec2.Port.tcp(ORCHESTRATOR_PORT),
      'Platform API can call orchestrator',
    );
    props.redisSecurityGroup.addIngressRule(this.serviceConstruct.securityGroup, ec2.Port.tcp(REDIS_PORT), 'Platform API Redis access');

    new ServiceAlarms(this, 'Alarms', {
      serviceName: props.serviceName,
      service: this.serviceConstruct.service,
    });
  }
}
